import asyncio
from storage import BOT_TOKEN, ADMINS
from service import *

from maxapi import Bot, Dispatcher
from maxapi.enums.intent import Intent
from maxapi.filters.command import CommandStart
from maxapi.types import MessageCreated, ContactAttachmentPayload
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.types import (
    ChatButton,  # deprecated: 0.9.14
    LinkButton,
    CallbackButton,
    RequestGeoLocationButton,
    MessageButton,
    ButtonsPayload,
    RequestContactButton,
    OpenAppButton,
    MessageCreated,
    MessageCallback,
    MessageChatCreated,  # deprecated: 0.9.14
    CommandStart,
    Command,
    Attachment,)

dp = Dispatcher()


async def check_sub(user_id:int, event: MessageCallback|MessageCreated) -> bool:
    # bot = event.bot
    is_subbed = bool(await bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id))
    if not is_subbed:
        text = 'Для пользования ботом необходимо подписаться на канал Кафе жарпышка'
        buttons = InlineKeyboardBuilder()
        buttons.row(LinkButton(text="Подписать на канал", url=CHANNEL_URL))
        buttons.row(CallbackButton(text="Проверить подписку", payload='check_sub'))
        await event.message.answer(text=text, attachments=[buttons.as_markup()])
        return False
    else:
        return True

@dp.message_created(Command("test"))
async def test(event: MessageCreated):
    user_id = event.from_user.user_id
    if user_id in ADMINS:
       await create_order(simpleOrder=simpleOrder(user_id=user_id, content=Content(content=[simpleProduct(prod_id=0, amount=1), simpleProduct(prod_id=0, amount=2)]), address='self take', comment='comment'), db=db, bot=bot)

    


@dp.message_created(Command("admin"))
async def show_admin_pannel(event: MessageCreated | MessageCallback):
    user_id = event.from_user.user_id
    # print(ADMINS)
    # print(user_id)
    if user_id not in ADMINS:
        return
        

    text = '''====Панель Администратора===='''
    kb = InlineKeyboardBuilder()
    kb.row(CallbackButton(text='Управление продукцией', payload='ctrl_prods'))
    # kb.row(CallbackButton(text='Статистика', payload='ctrl_prods'))
    # kb.row(CallbackButton(text='Управление продукцией', payload='ctrl_prods'))
    try:
        await event.answer(new_text=text, attachments=[kb.as_markup()])
    except AttributeError:
        await event.message.answer(text=text, attachments=[kb.as_markup()])
    
        

# @dp.message_created(Command("create_order"))
# async def test(event: MessageCreated):
#     user_id = event.from_user.user_id
#     if user_id in ADMINS:
#         await create_order(simpleOrder=simpleOrder(user_id=user_id, content=Content(content=[simpleProduct(prod_id=0, amount=1), simpleProduct(prod_id=0, amount=2)]), address='TEST', comment='TEST'), db=db, bot=bot)


@dp.message_created()
async def message(event: MessageCreated):
    # bot = event.bot
    user_id = event.from_user.user_id
    username = event.from_user.username or event.from_user.first_name or "anon"
    # phone = event.from_user.phone
    attachments = event.message.body.attachments or []
    phone = ""
    for attachment in attachments:
        if attachment.type == "contact" and attachment.payload is not None:
            phone = attachment.payload.vcf.phone
            print(phone)
            
    try:
        user: User = await db.add_user(user_id=user_id, username=username, phone=phone)
    except DataBaseError.UserAlreadyExists:
        user: User = await db.update_user(user_id=user_id, username=username, phone=phone)
    if not await check_sub(user_id=user_id, event=event):
        return
    print(user_id)

    
    builder = InlineKeyboardBuilder()
    builder.row(CallbackButton(text='text', payload='aaa'))
    # builder.row(OpenAppButton(text='App', web_app=''))
    builder.row(RequestContactButton(text='share'))

    text = 'Text'

    await event.message.answer(text=text, attachments=[builder.as_markup()])



async def ctrl_prods(callback: MessageCallback):
    user_id = callback.from_user.user_id
    if not user_id in ADMINS:
        return
    
    text = '''====Управление продукцией===='''
    kb = InlineKeyboardBuilder()
    for category in list(get_args(CATEGORIES)):   
        kb.row(CallbackButton(text=category, payload=f'ctrl:{category}'))

    kb.row(CallbackButton(text='Вернутся', payload='admin_pannel'))

    await callback.answer(new_text=text, attachments=[kb.as_markup()])

async def ctrl_category(callback: MessageCallback, category: CATEGORIES):
    user_id = callback.from_user.user_id
    if not user_id in ADMINS:
        return
    
    text = '''====Управление продукцией===='''
    kb = InlineKeyboardBuilder()
    prods: list[Product] = await prods_from_category(db=db, category=category)
    for prod in prods:
        status = "🟢" if prod.is_available else "🔴"
        kb.row(CallbackButton(text=f"{status}{prod.name}{status}", payload=f'ctrl_prod:{category}:{prod.prod_id}'))

    kb.row(CallbackButton(text='Вернутся', payload='ctrl_prods'))
    await callback.answer(new_text=text, attachments=[kb.as_markup()])


    
@dp.message_callback()
async def message_callback(callback: MessageCallback):
    user_id = callback.from_user.user_id
    payload =callback.callback.payload
    print(f"{payload = }")
    if payload == 'check_sub':
        if await check_sub(user_id=user_id, event=callback):
            await message(callback)

    elif payload.startswith('status:'):
        _, order_id, status = payload.split(":")
        # print(f"{order_id = }, {status = }")
        await change_order_status(order_id=order_id, status=status,db=db, message=callback)

    elif payload.startswith('update_info:'):
        _, order_id = payload.split(":")
        # print(f"{order_id = }")
        await update_info(order_id=order_id,db=db, message=callback)

    if user_id in ADMINS:
        if payload == 'admin_pannel':
            await show_admin_pannel(event=callback)

        elif payload == 'ctrl_prods':
            await ctrl_prods(callback=callback)

        elif payload.startswith('ctrl:'):
            _, category = payload.split(":")
            await ctrl_category(callback=callback, category=category)

        elif payload.startswith('ctrl_prod:'):
            _, category, prod_id = payload.split(":")
            prod:Product = await Product.from_id(prod_id=prod_id, db=db)
            await prod.change_availability(db=db)
            await ctrl_category(callback=callback, category=category)

async def test():
    print(now_str())
async def max_main(dataBase: DataBase, Bot:Bot):
    global db, bot
    bot = Bot
    db = dataBase
    await dp.start_polling(bot)


if __name__ == "__main__":
    global dataBase
    dataBase = asyncio.run(DataBase.create())
    print(f'bot started at{now_str()}')
    # asyncio.run(test())
    asyncio.run(max_main(dataBase))
    
