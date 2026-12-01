from fastapi import FastAPI

from app.routes import router

app = FastAPI(title="Acme Orders API", version="1.4.0")
app.include_router(router)
