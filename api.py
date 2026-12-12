import hashlib
import hmac
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import parse_qsl

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from storage import BOT_TOKEN, Content, DataBase, DataBaseError, simpleOrder
import service

BASE = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app):
    owned = not hasattr(app.state, 'db')
    if owned:
        app.state.db = await DataBase.create()
    try:
        yield
    finally:
        if owned:
            await app.state.db.connection.close()


app = FastAPI(title='Жарпышка', lifespan=lifespan)
app.mount('/frontend', StaticFiles(directory=BASE / 'frontend'), name='frontend')


def current_user(init_data: str = Header(default='', alias='X-Max-Init-Data')):
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
        data = dict(pairs)
        if len(data) != len(pairs) or not BOT_TOKEN:
            raise ValueError()
        
        signature = data.pop('hash')
        key = hmac.new(b'WebAppData', BOT_TOKEN.encode(), hashlib.sha256).digest()
        message = '\n'.join(f'{k}={v}' for k, v in sorted(data.items()))
        expected = hmac.new(key, message.encode(), hashlib.sha256).hexdigest()
        
        if not hmac.compare_digest(expected.encode(), signature.encode()):
            raise ValueError()
        
        if not -30 <= time.time() - int(data['auth_date']) <= 3600:
            raise ValueError()
        
        user = json.loads(data['user'])
        if not isinstance(user, dict) or type(user.get('id')) is not int:
            raise ValueError()
        return user
    
    except (ValueError, KeyError, TypeError):
        raise HTTPException(401, 'Откройте приложение заново через MAX') from None


@app.get('/', include_in_schema=False)
def root():
    return FileResponse(BASE / 'frontend' / 'index.html')


@app.get('/products')
async def get_products(request: Request):
    db: DataBase = request.app.state.db
    return await db.load_products()


@app.get('/product-image/{prod_id}', include_in_schema=False)
async def product_image(prod_id: int, request: Request):
    try:
        product = await request.app.state.db.get_product(prod_id)
    except DataBaseError.ProductDoesntExists:
        raise HTTPException(404, 'Фото не найдено') from None
    
    if not product.source:
        raise HTTPException(404, 'Фото не найдено')
    
    path = (BASE / product.source).resolve()
    if not path.is_relative_to((BASE / 'files').resolve()) or not path.is_file():
        raise HTTPException(404, 'Фото не найдено')
    
    return FileResponse(path)


@app.get('/me')
def me(user=Depends(current_user)):
    return {'user_id': user['id'], 'name': user.get('first_name', '')}


@app.get('/order/{order_id}')
async def get_an_order(order_id: int, request: Request, user=Depends(current_user)):
    try:
        order = await request.app.state.db.get_order(order_id)
    except DataBaseError.OrderDoesntExists:
        raise HTTPException(404, 'Заказ не найден') from None

    if order.user_id != user['id']:
        raise HTTPException(404, 'Заказ не найден')

    return order.as_dict()


class Checkout(BaseModel):
    content: Content
    address: str = Field(min_length=1, max_length=500)
    comment: str = Field(default='', max_length=1000)
    phone: str = Field(min_length=5, max_length=30)


@app.post('/order', status_code=201)
async def create_an_order(request: Request, order: Checkout, user=Depends(current_user)):
    db = request.app.state.db
    if not order.address.strip() or not order.phone.strip():
        raise HTTPException(422, 'Укажите адрес и телефон')

    body = simpleOrder(user_id=user['id'], content=order.content,
                       address=order.address.strip(),
                       comment=f'Телефон: {order.phone.strip()}\n{order.comment.strip()}')

    try:
        savedOrder = await db.create_order_from_simple(body)
    except (ValueError, DataBaseError.ProductDoesntExists) as exc:
        raise HTTPException(409, str(exc)) from None

    notification_sent = False
    bot = getattr(request.app.state, 'bot', None)
    if bot is not None:
        try:
            await service.notify_order(savedOrder, db, bot)
            notification_sent = True
        except Exception:
            logging.getLogger(__name__).exception('Order %s notification failed', savedOrder.order_id)
    return {**savedOrder.as_dict(), 'notification_sent': notification_sent}
