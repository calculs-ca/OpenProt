import json
import logging
import os
import pathlib
import traceback

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from openprot_pipelines.api.routes import init_routes

fast_api_debug = os.environ.get("FAST_API_DEBUG")
fast_api_debug = fast_api_debug is not None and fast_api_debug == "True"


logger = logging.getLogger("openprot.api")

def _configure_logging():

    log_conf_file = os.environ.get("OPENPROT_LOG_CONF")

    if log_conf_file is not None:
        with open(log_conf_file) as f:
            conf = json.loads(f.read())

            handlers = conf["handlers"]

            for k, handler in handlers.items():
                handler_class = handler["class"]
                if handler_class == "logging.FileHandler":
                    filename = handler.get("filename")
                    if filename is None or filename == "":
                        raise Exception(f"logging.FileHandler '{k}' has no filename attribute in {log_conf_file}")
                    if "$" in filename:
                        filename = os.path.expandvars(filename)
                        handler["filename"] = os.path.expandvars(filename)

            logging.config.dictConfig(conf)
        logger.info("using logging conf: %s", log_conf_file)


_configure_logging()

app = FastAPI()


@app.exception_handler(Exception)
async def my_exception_handler(request, exc):
    stack_trace = ''.join(traceback.TracebackException.from_exception(exc).format())
    logger.error(stack_trace)
    return JSONResponse(
        status_code=500,
        content={
            f"error": "UnhandledException",
            "stack_trace": stack_trace
        }
    )


origins = ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

init_routes("/api/2.0", app)