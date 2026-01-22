# auth_mongo.py
import bcrypt
import jwt
import os
from datetime import datetime, timedelta
from dotenv import load_dotenv
from db_mongo import users_coll

load_dotenv()
JWT_SECRET = os.getenv("JWT_SECRET", "change_this_secret")
JWT_ALGORITHM = "HS256"
JWT_EXP_MINUTES = int(os.getenv("JWT_EXP_MINUTES", "120"))

def hash_password(password: str) -> bytes:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())

def verify_password(hashed, plain_password: str) -> bool:
    # Normalize types: stored hashed might be bytes or str
    if isinstance(hashed, str):
        hashed = hashed.encode("utf-8")
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed)

def create_token(username: str, roles: list = None):
    if roles is None: roles = ["user"]
    payload = {
        "sub": username,
        "roles": roles,
        "exp": datetime.utcnow() + timedelta(minutes=JWT_EXP_MINUTES),
        "iat": datetime.utcnow()
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    # PyJWT v2 returns str
    return token

def decode_token(token: str):
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except Exception:
        return None

def register_user(username: str, password: str, roles: list = None):
    if roles is None: roles = ["user"]
    hashed = hash_password(password)
    try:
        users_coll.insert_one({
            "username": username,
            "password": hashed,   # pymongo will store bytes
            "roles": roles,
            "created_at": datetime.utcnow()
        })
        return True, None
    except Exception as e:
        # duplicate key will raise
        return False, str(e)

def authenticate_user(username: str, password: str):
    user = users_coll.find_one({"username": username})
    if not user:
        return False, "user-not-found"
    if verify_password(user["password"], password):
        token = create_token(username, roles=user.get("roles", ["user"]))
        return True, token
    return False, "invalid-password"
