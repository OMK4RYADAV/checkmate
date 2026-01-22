# db_mongo.py
from pymongo import MongoClient
import os
from dotenv import load_dotenv

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
DB_NAME = os.getenv("MONGO_DBNAME", "chequemate")

client = MongoClient(MONGO_URI)
db = client[DB_NAME]

# Collections
users_coll = db["users"]
cheques_coll = db["cheques"]

# ensure unique username
try:
    users_coll.create_index("username", unique=True)
except Exception:
    pass
