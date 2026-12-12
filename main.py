import uvicorn
from max import Bot, max_main
from api import app
from storage import DataBase, asyncio, BOT_TOKEN
from maxapi.enums.parse_mode import Format
FORMAT = Format.HTML
bot = Bot(token=BOT_TOKEN, format=FORMAT)

config = uvicorn.Config(
    app=app,
    host="127.0.0.1",
    port=8000,
    log_level="info",
)
server = uvicorn.Server(config)

async def main():
    db = await DataBase.create()
    app.state.bot = bot
    app.state.db = db
    await asyncio.gather(max_main(dataBase=db, Bot=bot), server.serve())

if __name__ == "__main__":
   asyncio.run(main())
   