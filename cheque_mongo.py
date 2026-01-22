# cheque_mongo.py
from db_mongo import cheques_coll
from datetime import datetime

def save_cheque_one(details: dict):
    doc = {
        "image_name": details.get("image_name"),
        "bank_name": details.get("bank_name"),
        "date": details.get("date"),
        "payee_name": details.get("payee_name"),
        "amount_words": details.get("amount_words"),
        "amount_numbers": details.get("amount_numbers"),
        "account_number": details.get("account_number"),
        "cheque_number": details.get("cheque_number"),
        "created_at": datetime.utcnow()
    }
    res = cheques_coll.insert_one(doc)
    return res.inserted_id

def bulk_save_cheques(list_of_results):
    docs = []
    for r in list_of_results:
        details = r["details"]
        # normalize number conversion
        amount_numbers = 0.0
        try:
            if details.get("Amount in Numbers"):
                amount_numbers = float(str(details.get("Amount in Numbers")).replace(",", "").strip())
        except:
            amount_numbers = 0.0

        doc = {
            "image_name": r.get("image"),
            "bank_name": details.get("Bank Name"),
            "date": details.get("Date"),
            "payee_name": details.get("Payee Name"),
            "amount_words": details.get("Amount in Words"),
            "amount_numbers": amount_numbers,
            "account_number": details.get("Account Number"),
            "cheque_number": details.get("Cheque Number"),
            "raw_details": details,
            "created_at": datetime.utcnow()
        }
        docs.append(doc)
    if docs:
        return cheques_coll.insert_many(docs).inserted_ids
    return []
