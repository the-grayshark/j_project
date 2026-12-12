import aiosqlite
from aiosqlite import Connection
import asyncio
import sqlite3
import json
from pathlib import Path
import time
from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime, timezone, timedelta
from typing import Literal, get_args
import phonenumbers
import os
from dotenv import load_dotenv
from maxapi.enums.parse_mode import Format
load_dotenv()


BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / ".db"
ORDER_STATUSES= Literal['waiting', 'rejected', 'accepted', 'cooking', 'on_the_way', 'finished', 'failed']
RU_ORDER_STATUSES= Literal['Ожидает принятия', 'Отклонен', 'Принят в работу', 'Готовится', 'В пути', 'Завершен', 'Неудался']
TZ = timezone(timedelta(hours=11))
CATEGORIES = Literal['Жареное', 'Печеное', 'Фаст-фуд', 'Десерты', 'Пироги на заказ', 'Напитки']
FORMAT = Format.HTML


BOT_TOKEN = os.getenv('BOT_TOKEN')
MAIN_GROUP = int(os.getenv('MAIN_GROUP'))
CHANNEL_ID = int(os.getenv('CHANNEL_ID'))
CHANNEL_URL = os.getenv('CHANNEL_URL')
ADMINS:list = list(map(int, os.getenv('ADMINS').split(", ")))
 
def repr_status(status:ORDER_STATUSES, reason: str = ""):
    statuses = dict(zip(list(get_args(ORDER_STATUSES)), ['Ваш заказ ждет принятия', f'Ваш заказ отклонен по причине\n {reason}', 'Ваш принят в работу', 'Ваш заказ готовится', 'Ваш заказ в пути', 'Ваш заказ доставлен', '']))
    return statuses[status]

def next_status(status:ORDER_STATUSES) -> str|None:
    statuses = list(get_args(ORDER_STATUSES))
    next_status = statuses[statuses.index(status) + 1] 
    return next_status

def status_to_ru(status:ORDER_STATUSES) -> str:
    statuses = dict(zip(list(get_args(ORDER_STATUSES)), list(get_args(RU_ORDER_STATUSES))))
    # print(statuses)
    return statuses[status]

def status_to_eng(status:RU_ORDER_STATUSES) -> str:
    statuses = dict(zip(list(get_args(RU_ORDER_STATUSES)), list(get_args(ORDER_STATUSES))))
    return statuses[status]

def now_str() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")

def is_poss_num(number:str) -> bool:
    return phonenumbers.is_possible_number(numobj=phonenumbers.parse(number))

# def save_product(prod_id: int, name:str, price:int, description: str, categories:list) -> None:
#     product = {str(prod_id):{"prod_id": prod_id, "name":name, "price": price, "description": description, "categories":categories}}
#     products = product
#     if (BASE_DIR / "products.json").exists():
#         products = load_products()
#         products.update(product)
#     with open(BASE_DIR / "products.json", "w") as f:
#         json.dump(products, f, indent=2)

# def load_products() -> dict|None:
#     if not (BASE_DIR / "products.json").exists():
#         return
#     with open(BASE_DIR / "products.json", "r") as f:
#         return json.load(f)
# def get_product(prod_id:int|str) -> Product:
#     json = load_products().get(str(prod_id), None)
#     product = Product.from_json(json)
#     return product






class Content(BaseModel):
    content: list[ContentItem] = Field(min_length=1)

    def count_price(self) -> int:
        total_price = 0
        for item in self.content:
            total_price += item.total_price()
        return total_price

    @classmethod
    def from_str(cls, str: str):
        json_items = json.loads(str)
        content: list[ContentItem] = []

        for json_item in json_items:
            item = ContentItem.from_json(json=json_item)
            content.append(item)

        return cls(content=content)
    
    def as_dicts(self) -> list[dict]:
        return [product.as_json() for product in self.content]
    def __str__(self):
        return json.dumps([product.as_json() for product in self.content])
    
    def __repr__(self):
        text = ''
        for item in self.content:
            text += f" {item.name}: {item.amount}шт\n"
        return text      




class simpleProduct(BaseModel):
    prod_id: int = Field(description='id of product', examples=[0])
    amount: int = Field(gt=0, description="amount of products")

    def json(self) -> dict[str, int]:
        return {str(self.prod_id):self.amount}

    @classmethod
    def from_json(cls, json:dict) -> simpleProduct:
        for prod_id, amount in json.items():
            return cls(prod_id=prod_id, amount=amount)
        
    async def as_ContentItem(self, db:DataBase) -> ContentItem:
        prod = Product.from_id(prod_id=self.prod_id, db=db)
        return ContentItem.from_row(row=[self.prod_id, prod.name, prod.price, self.amount])




class simpleOrder(BaseModel):
    user_id: int = Field(description="max user id", examples=[0])
    content: Content 
    address: str = ""
    comment: str = ""



class User(BaseModel):
    user_id: int
    username: str = "anon"
    balance: int = 0
    phone: str|None = None
    reg_at: str = Field(default_factory=now_str)
    
    @classmethod
    def from_row(cls, row:list) -> User:
        user_id, username, balance, phone, reg_at = row

        return cls(
            user_id=user_id,
            username=username,
            balance=balance,
            phone=phone,
            reg_at=reg_at,
        )

    @classmethod
    def from_json(cls, json:dict) -> User:
        uuid, un, blnc, reg_at = json['uuid'], json['username'], json['balance'], json['reg_at']
        return cls(uuid=uuid, username=un, balance = blnc, reg_at=reg_at)

    async def add_balance(self, sum:int, db: DataBase) -> None:
        self.balance += sum
        await db.add_user_balance(user_id=self.user_id, sum=sum)



class Order(BaseModel):
    order_id:int
    user_id: int
    status: ORDER_STATUSES
    sum: int
    content: Content
    address: str
    comment: str = 'нет комментария'
    created_at: str = now_str()
    
    @classmethod
    def from_row(cls, row:list) -> Order:
        order_id, user_id, status, sum, content, address, comment, created_at= row

        return cls(
            order_id=order_id,
            user_id=user_id,
            status=status,
            sum=sum,
            content=Content.from_str(content),
            address=address,
            comment=comment,
            created_at=created_at
        )

    @classmethod
    def from_json(cls, json:dict) -> Order:
        order_id, user_id, status, created_at, sum, content, address, comment = json['order_id'], json['user_id'], json['status'], json['created_at'], json['sum'], json['content'], json['address'], json.get('comment', None)
        return cls(order_id=order_id, user_id=user_id, status = status, created_at=created_at, sum=sum, content=content, address=address, comment=comment)
    
    @classmethod
    async def from_id(cls, order_id:int, db:DataBase) -> Order:
        # order_id, user_id, status, created_at, sum, content, address, comment = json['order_id'], json['user_id'], json['status'], json['created_at'], json['sum'], json['content'], json['address'], json.get('comment', None)
        # return cls(order_id=order_id, user_id=user_id, status = status, created_at=created_at, sum=sum, content=content, address=address, comment=comment)
        return await db.get_order(order_id=order_id)

    async def change_status(self, status: ORDER_STATUSES, db: DataBase) -> None:
        self.status = status
        await db.change_order_status(order_id=self.order_id, status=status)

    async def simple(self) -> simpleOrder:
        simpleOrder(user_id=self.user_id, content=self.content, address=self.address, comment=self.comment)

    def service_str(self) -> str:
        text = f"""заказ №{self.order_id}
Время создания: {self.created_at}
Заказывающий: {self.user_id}
Статус: <b>{status_to_ru(self.status)}</b>
Сумма: {self.sum}₽
Адрес: {self.address}
Содержимое: 
{self.content.__repr__()}
Коментарий: {self.comment}
"""
        return text
    
    def client_str(self) -> str:
        text = f"""Данные вашего заказа №{self.order_id}
Время создания: {self.created_at}
Статус: <b>{status_to_ru(self.status)}</b>
Сумма: {self.sum}₽
Адрес: {self.address}
Содержимое:
{self.content.__repr__()}
Коментарий: {self.comment}

Информация по заказу будет доступна в этом чате
"""
        return text

    def as_dict(self) -> dict:
        # parameters = [self.order_id, self.user_id, self.status, self.sum, self.content.as_dicts(), self.address, self.comment,self.created_at]
        d = {"order_id": self.order_id, 
             "user_id": self.user_id, 
             "status": self.status, 
             "sum": self.sum, 
             "content": self.content.as_dicts(), 
             "address": self.address, 
             "comment": self.comment, 
             "created_at": self.created_at}
        return d

    
class Product(BaseModel):
    # model_config = ConfigDict(frozen=True)

    prod_id:int
    group_id: int | None = None
    name: str
    price: int
    description: str
    weight: int = 0
    categories: tuple[CATEGORIES, ...]
    is_available: bool = False
    source: str | None = None

    @classmethod
    def from_json(cls, json:dict) -> Product:
        prod_id, group_id, name, price, description, weight, categories, is_available, source = json['prod_id'], json['name'], json['price'], json['description'], json['categories'], json['is_available'], json['source']
        return cls(
            prod_id=prod_id,
            group_id=group_id,
            name=name,
            price=price,
            description=description,
            weight=weight,
            categories=categories,
            is_available=is_available,
            source=source,
            )

    @classmethod
    async def from_id(cls, prod_id:int, db:DataBase) -> Product:
        return await db.get_product(prod_id)

    @classmethod
    def from_row(cls, row:list) -> Product:
        prod_id, group_id, name, price, description, weight, categories, is_available, source= row
        # print(tuple(json.loads(categories)))
        return cls(
            prod_id=prod_id,
            group_id=group_id,
            name=name,
            price=price,
            description=description,
            weight=weight,
            categories=tuple(json.loads(categories)),
            is_available=is_available,
            source=source,
        )
    def as_json(self):
        return {
        "prod_id":self.prod_id,
        "group_id":self.group_id,
        "name":self.name,
        "price":self.price,
        "description":self.description,
        "weight":self.weight,
        "categories":self.categories,
        "is_available":self.is_available,
        "source":self.source}

    async def change_availability(self, db:DataBase):
        self.is_available = not self.is_available
        await db.change_product_availability(prod_id=self.prod_id, is_available=self.is_available)

class ContentItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    prod_id:int
    name: str
    unit_price: int
    amount: int 

    @classmethod
    def from_json(cls, json:dict) -> ContentItem:
        prod_id, name, unit_price, amount = json['prod_id'], json['name'], json['unit_price'],  json['amount']
        return cls(
            prod_id=prod_id,
            name=name,
            unit_price=unit_price,
            amount=amount
            )

    @classmethod
    def from_row(cls, row:list) -> ContentItem:
        "input: prod_id, name, unit_price, amount"
        prod_id, name, unit_price, amount= row
        return cls(
            prod_id=prod_id,
            name=name,
            unit_price=unit_price,
            amount=amount
            )
    
    def as_json(self) -> dict[str,str]:
        return {
        "prod_id":self.prod_id,
        "name":self.name,
        "unit_price":self.unit_price,
        "amount":self.amount
        }

    def total_price(self) -> int:
        return self.unit_price * self.amount


async def init_db(db) -> None:
    await db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id     INTEGER PRIMARY KEY,
            username    TEXT NOT NULL,
            balance     INTEGER NOT NULL DEFAULT 0,
            phone       TEXT NOT NULL, 
            reg_at      TEXT NOT NULL 
        )
    """)
    await db.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            order_id    INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER, 
            status      TEXT NOT NULL CHECK (status IN ('waiting', 'rejected', 'accepted', 'cooking', 'on_the_way', 'finished', 'failed')), 
            sum         INTEGER NOT NULL, 
            content     TEXT NOT NULL CHECK (json_valid(content)),
            address     TEXT NOT NULL,
            comment     TEXT NOT NULL,
            created_at  TEXT NOT NULL
        )
    """)
    await db.execute("""
        CREATE TABLE IF NOT EXISTS products (
            prod_id         INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id        INTEGER,
            name            TEXT NOT NULL, 
            price           INTEGER NOT NULL,
            description     TEXT NOT NULL,
            weight          INTEGER NOT NULL,
            categories      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(categories) AND json_type(categories) = 'array'),
            is_available    BOOLEAN NOT NULL DEFAULT 0 CHECK (is_available IN (0, 1)),
            source          TEXT NOT NULL
        )
    """)
    await db.commit()



class DataBaseError(Exception):
    """Exception raised for errors in data base."""
    class UserAlreadyExists(Exception):
        pass
    class UserDoesntExists(Exception):
        pass
    class OrderDoesntExists(Exception):
        pass
    class ProductDoesntExists(Exception):
        pass



class MaxError(Exception):
    class CantSendToChat(Exception):
        pass



# class ServiceError()

class DataBase():
    def __init__(self, conn: Connection):
        self.connection: Connection = conn

    @classmethod
    async def create(cls) -> DataBase:
        connection = await aiosqlite.connect(DB_PATH)
        await init_db(connection)
        return cls(connection)


    
    async def add_user(self, user_id: int, username: str, phone:str = "") -> User:
        try:
            reg_at = now_str()
            # print((vk, pk, un, reg_at))
            await self.connection.execute(
                "INSERT INTO users (user_id, username, phone, reg_at) VALUES (?,?,?,?)",
                (user_id, username, phone, reg_at),
            )
            await self.connection.commit()
            user = await self.get_user(user_id)
            return user
    
        except sqlite3.IntegrityError as e:
            if str(e) == "UNIQUE constraint failed: users.user_id":
                raise DataBaseError.UserAlreadyExists('user with this user_id is already exists') from e
            raise

    async def update_user(self, user_id: int, username: str, phone:str = "") -> User:
            # try:        
            # print((vk, pk, un, reg_at))
            await self.connection.execute(
                'UPDATE users SET username = ?, phone = ? WHERE user_id = ?', (username, phone, user_id)
            )
            await self.connection.commit()
            user = await self.get_user(user_id)
            return user
        
            # except sqlite3.IntegrityError as e:
            #     if e == "UNIQUE constraint failed: users.user_id":
            #         raise DataBaseError.UserAlreadyExists('user with this user_id is already exists')

        
    async def get_user(self, user_id: int) -> User:
        async with self.connection.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
               
        try:
            user: User = User.from_row(row)
            return user
        
        except TypeError:
            raise DataBaseError.UserDoesntExists('input user_id doesnt exists')


        
    async def add_user_balance(self, user_id: int, sum: int) -> None:
        current_balance = (await self.get_user(user_id)).balance
        await self.connection.execute('UPDATE users SET balance = ? WHERE user_id = ?', (current_balance + sum, user_id))
        await self.connection.commit()


        
    async def create_order(self, user_id: int, content:Content, address:str, comment:str) -> Order:
            # print(str(content))
            async with self.connection.execute(
                "INSERT INTO orders (user_id, status, sum, content, address, comment, created_at) VALUES (?,?,?,?,?,?,?)",
                (user_id, 'waiting', content.count_price(), str(content), address, comment, now_str()),
            ) as cursor:
                order_id = cursor.lastrowid
            await self.connection.commit()
            # print(order_id)
            return await self.get_order(order_id)


    
    async def create_order_from_simple(self, order:simpleOrder):
        return await self.create_order(user_id=order.user_id, content=order.content, address=order.address, comment=order.comment)


    
    async def get_order(self, order_id: int) -> Order:
        async with self.connection.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)) as cur:
            row = await cur.fetchone()
            # print(row)   
        try:
            order = Order.from_row(row)
            return order
        except TypeError:
            raise DataBaseError.OrderDoesntExists('input order_id doesnt exists')


        
    async def change_order_status(self, order_id: int, status: ORDER_STATUSES) -> None:
        async with self.connection.execute(
            'UPDATE orders SET status = ? WHERE order_id = ?', 
            (status, order_id)
        ) as cursor:
            updated_rows = cursor.rowcount
        await self.connection.commit()

        if updated_rows == 0:
            raise DataBaseError.OrderDoesntExists(f"Заказ {order_id} не найден") # check
    
    async def get_product(self, prod_id) -> Product:
        async with self.connection.execute("SELECT * FROM products WHERE prod_id = ?", (prod_id,)) as cur:
            row = await cur.fetchone()
            
        try:
            order = Product.from_row(row)
            return order
        except TypeError:
            raise DataBaseError.ProductDoesntExists('input prod_id doesnt exists')

    # async def get_product(self, prod_id) -> Product:
    #     async with self.connection.execute("SELECT * FROM products WHERE prod_id = ?", (prod_id,)) as cur:
    #         row = await cur.fetchone()
            
    #     try:
    #         order = Product.from_row(row)
    #         return order
    #     except TypeError:
    #         raise DataBaseError.ProductDoesntExists('input prod_id doesnt exists')
            
    async def load_products(self) -> list[Product]:
        async with self.connection.execute("SELECT * FROM products ORDER BY prod_id") as cur:
            rows = await cur.fetchall()

        products = []
        for row in rows:
            products.append(Product.from_row(row))

        return products


    async def change_product_availability(self, prod_id: int, is_available: bool):
        async with self.connection.execute(
            'UPDATE products SET is_available = ? WHERE prod_id = ?', 
            (int(is_available), prod_id)
        ) as cursor:
            updated_rows = cursor.rowcount

        await self.connection.commit()
        # try:
        if updated_rows == 0:
            raise DataBaseError.ProductDoesntExists(f"Товар {prod_id} не найден")

async def test():
    db = await DataBase.create()
    # await db.change_order_status(order_id=10, status='accepted')
    # print(status_to_ru('accepted'))
    # order:Order = await Order.from_id(order_id=1, db=db)

    p = Product.as_json()
    print(p)
    # j = json.dumps(d)
    # print(j)


if __name__ == "__main__":
    asyncio.run(test())
