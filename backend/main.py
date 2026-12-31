import os
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.db import Error
from app.routes import admin, competition, integrity

load_dotenv()
app = FastAPI(title="Alabama Young Programmer's Competition", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type"])
for router in (admin.router, admin.admin, competition.router, competition.contest, integrity.router):
    app.include_router(router, prefix="/api/v1")


@app.middleware("http")
async def private(request: Request, call_next):
    if int(request.headers.get("content-length") or 0) > 3500000:
        return JSONResponse({"detail": "Request too large"}, 413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(Error)
async def failure(request, exc):
    return JSONResponse({"detail": exc.message}, exc.status)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    field = ".".join(map(str, exc.errors()[0]["loc"]))
    return JSONResponse({"detail": "Invalid " + field}, 422)
