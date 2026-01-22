# main.py
import streamlit as st
from dotenv import load_dotenv
import os
import pandas as pd
import json
import csv

# Auth + DB
from auth_mongo import register_user, authenticate_user, decode_token
from cheque_mongo import bulk_save_cheques

# Extractor
from extractor import extract_cheque_details_from_image, extract_images_from_pdf_filelike

# -------------- Load ENV ----------------
load_dotenv()

# --------- Page Config (Must be FIRST command) -------
st.set_page_config(page_title="CheckMate — Cheque Extractor", page_icon="🧾", layout="centered")


# ------------------------------------------
# Session State Initialization
# ------------------------------------------
def init_session():
    for k, v in {
        "logged_in": False,
        "current_user": None,
        "current_page": "Login",
        "uploaded_pdf": None,
        "images": None,
        "results": None,
        "token": None,
    }.items():
        st.session_state.setdefault(k, v)

init_session()

# ------------------------------------------
# HELPERS
# ------------------------------------------
def require_login():
    if not st.session_state["logged_in"]:
        st.error("Please login first.")
        st.stop()

    payload = decode_token(st.session_state["token"])
    if not payload:
        st.warning("Session expired. Login again.")
        st.session_state["current_page"] = "Login"
        st.session_state["logged_in"] = False
        st.stop()

# Cache extraction to prevent repeated calls
def run_extraction(images):
    final = []
    for idx, img in enumerate(images):
        with st.spinner(f"🔍 Processing cheque {idx+1}/{len(images)}..."):
            extracted = extract_cheque_details_from_image(img)
        final.append({"image": f"Page {idx+1}", "details": extracted})
    return final


# ------------------------------------------
# Signup Page
# ------------------------------------------
def signup_page():
    st.title("🆕 Create Account")

    with st.form("signup_form"):
        username = st.text_input("Username")
        pwd = st.text_input("Password", type="password")
        confirm = st.text_input("Confirm Password", type="password")
        submit = st.form_submit_button("Sign Up")

    if submit:
        if pwd != confirm:
            st.error("Passwords do not match.")
        else:
            ok, err = register_user(username, pwd)
            if ok:
                st.success("Account created successfully! Login now.")
                st.session_state["current_page"] = "Login"
                st.rerun()
            else:
                st.error(f"Signup failed: {err}")

    if st.button("⬅ Back to Login"):
        st.session_state["current_page"] = "Login"
        st.rerun()

# ------------------------------------------
# Login Page
# ------------------------------------------
def login_page():
    st.title("🔐 Login to CheckMate")

    with st.form("login_form"):
        username = st.text_input("Username")
        pwd = st.text_input("Password", type="password")
        submit = st.form_submit_button("Login")

    if submit:
        ok, token_or_msg = authenticate_user(username, pwd)
        if ok:
            st.success("Login Successful ✔")
            st.session_state["logged_in"] = True
            st.session_state["current_user"] = username
            st.session_state["token"] = token_or_msg
            st.session_state["current_page"] = "Upload PDF"
            st.rerun()
        else:
            st.error("Invalid login credentials.")

    if st.button("Create Account"):
        st.session_state["current_page"] = "Signup"
        st.rerun()


# ------------------------------------------
# Upload PDF Page
# ------------------------------------------
def upload_pdf():
    require_login()
    st.title("📄 Upload Cheque PDF")

    upload = st.file_uploader("Upload cheque PDF", type=["pdf"])

    if upload:
        # NEW: reset state for fresh run
        st.session_state["uploaded_pdf"] = upload
        st.session_state["images"] = None
        st.session_state["results"] = None

        st.success("File uploaded!")
        st.session_state["current_page"] = "Process"
        st.rerun()


# ------------------------------------------
# Process Images Page
# ------------------------------------------
def process_page():
    require_login()
    st.title("🖼 Extracting Images...")

    pdf = st.session_state["uploaded_pdf"]
    if not pdf:
        st.error("No PDF found. Upload first.")
        st.session_state["current_page"] = "Upload PDF"
        st.rerun()

    with st.spinner("Extracting images..."):
        imgs = extract_images_from_pdf_filelike(pdf)

    st.session_state["images"] = imgs
    st.success(f"Extracted {len(imgs)} image(s).")

    st.session_state["current_page"] = "Extract Fields"
    st.rerun()

# ------------------------------------------
# Extract Fields Page
# ------------------------------------------
def results_page():
    require_login()
    st.title("📑 Extracted Cheque Details")

    images = st.session_state["images"]

    if not images:
        st.error("No extracted images found.")
        st.stop()

    if st.session_state["results"] is None:
        with st.spinner("Running AI extraction..."):
            st.session_state["results"] = run_extraction(images)

    results = st.session_state["results"]

    # Display Table
    flat = [{**{"Image": r["image"]}, **r["details"]} for r in results]
    df = pd.DataFrame(flat)
    st.table(df)

    # Save to DB
    if st.button("💾 Save to MongoDB"):
        inserted = bulk_save_cheques(results)
        st.success(f"Saved {len(inserted)} records to DB ✔")

    # Download Buttons
    json_bytes = json.dumps(results, indent=4).encode()
    csv_str = df.to_csv(index=False).encode()

    st.download_button("⬇ Download JSON", json_bytes, "cheques.json", "application/json")
    st.download_button("⬇ Download CSV", csv_str, "cheques.csv", "text/csv")

# ------------------------------------------
# Sidebar Navigation
# ------------------------------------------
with st.sidebar:
    st.title("📌 Menu")

    if st.session_state["logged_in"]:
        st.write(f"👤 {st.session_state['current_user']}")

        if st.button("Upload PDF"):
            # NEW: clear previous run
            st.session_state["uploaded_pdf"] = None
            st.session_state["images"] = None
            st.session_state["results"] = None
            st.session_state["current_page"] = "Upload PDF"
            st.rerun()

# ------------------------------------------
# Router
# ------------------------------------------
page = st.session_state["current_page"]

if page == "Login":
    login_page()
elif page == "Signup":
    signup_page()
elif page == "Upload PDF":
    upload_pdf()
elif page == "Process":
    process_page()
elif page == "Extract Fields":
    results_page()
else:
    login_page()