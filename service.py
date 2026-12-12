from storage import *
from maxapi import Bot
from maxapi.exceptions.max import MaxApiError
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types import CallbackButton, OpenAppButton, MessageCallback
from maxapi.enums.parse_mode import Format

UPDATE_KB = InlineKeyboardBuilder()
UPDATE_KB.row(CallbackButton(text='Обновить информацию о заказе', payload='update_info'))
FORMAT = Format.HTML
# UPDATE_ORDER_KB.row(CallbackButton(text='Отклонить по причине', payload='status:rejected'))

async def create_order(simpleOrder:simpleOrder, db:DataBase, bot: Bot) -> None:
    order = await db.create_order_from_simple(simpleOrder)
    try:
        service_kb = InlineKeyboardBuilder()
        service_kb.row(CallbackButton(text='Принять', payload=f'status:{order.order_id}:accepted'))
        service_kb.row(CallbackButton(text='Отклонить по причине', payload=f'status:{order.order_id}:rejected'))
        await bot.send_message(chat_id=MAIN_GROUP, text=order.service_str(), attachments=[service_kb.as_markup()])
    except MaxApiError:
        raise MaxError.CantSendToChat("cant send to MAIN_GROUP")
    
    try:
        client_kb = InlineKeyboardBuilder()
        client_kb.row(CallbackButton(text='Обновить информацию о заказе', payload=f'update_info:{order.order_id}'))
        await bot.send_message(user_id=order.user_id, text=order.client_str(), attachments=[client_kb.as_markup()])
    except MaxApiError:
        raise MaxError.CantSendToChat(f"cant send to user {order.user_id}")

async def change_order_status(order_id:int, status:ORDER_STATUSES, db:DataBase, message:MessageCallback) -> None:
    order = await Order.from_id(order_id=order_id, db=db)
    await order.change_status(status=status, db=db)
    bot = message.bot
    try:
        attachments =[]
        if order.status not in ['finished', "failed", "rejected"]:
            next_stat = next_status(status)
            btn_text = status_to_ru(next_stat)
            service_kb = InlineKeyboardBuilder()
            service_kb.row(CallbackButton(text=btn_text, payload=f'status:{order.order_id}:{next_stat}'))
            attachments=[service_kb.as_markup()]
        await message.edit(text=order.service_str(), attachments=attachments)
    except MaxApiError:
        raise MaxError.CantSendToChat("cant send to MAIN_GROUP")
 
    try:
        await bot.send_message(user_id=order.user_id, text=repr_status(order.status))
    except MaxApiError:
        raise MaxError.CantSendToChat(f"cant send to user {order.user_id}")

async def update_info(order_id:int, db:DataBase, message:MessageCallback) -> None:
    order = await Order.from_id(order_id=order_id, db=db)
    client_kb = InlineKeyboardBuilder()
    client_kb.row(CallbackButton(text='Обновить информацию о заказе', payload=f'update_info:{order.order_id}'))
    await message.edit(text=order.client_str(), attachments=[client_kb.as_markup()])

async def prods_from_category(db:DataBase, category: CATEGORIES) -> list[Product]:
    prods = await db.load_products()
    result = []
    for prod in prods: 
        if category in prod.categories:
            result.append(prod)

    return result

    # print(not prod_availability)
