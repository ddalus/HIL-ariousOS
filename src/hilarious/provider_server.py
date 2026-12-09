
import os

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder

from .models import Resource, Site


# shows what serever this uni reps
SITE_ID = os.getenv("HIL_SITE_ID", "UML").upper()


# # mock hardware
# INVENTORIES = {
#     "UML": [
#         Resource(
#             resource_id="UML-SOLAR-001",
#             resource_type="solar_panels",
#             site_id="UML",
#             simulator_id="UML-SIM-001"
#         ),
#         Resource(
#             resource_id="UML-SOLAR-002",
#             resource_type="solar_panels",
#             site_id="UML",
#             simulator_id="UML-SIM-001"
#         )
#     ],
#     "NYU": [
#         Resource(
#             resource_id="NYU-RECLOSER-001",
#             resource_type="recloser",
#             site_id="NYU",
#             simulator_id="NYU-SIM-001"
#         )
#     ]
# }

# if SITE_ID not in INVENTORIES:
#     raise ValueError(f"Unknown provider: {SITE_ID}")



# site = Site(
#     site_id=SITE_ID,
#     name=f"{SITE_ID} HIL Provider",
#     resources=INVENTORIES[SITE_ID]
# )


# # makes providered api
# app = FastAPI(title=f"HIL-ariousOS {SITE_ID} Provider")


# @app.get("/")
# def home():
#     return {
#         "site_id": site.site_id,
#         "message": "Provider online"
#     }


# @app.get("/resources")
# def list_resources():
#     return {
#         "site_id": site.site_id,
#         "resources": jsonable_encoder(site.resources)
#     }
