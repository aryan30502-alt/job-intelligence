"""
debug_api.py — Run this ONCE to test your NVIDIA NIM API key.
Usage: python debug_api.py
"""
import os
import json
import urllib.request
import urllib.error
from dotenv import load_dotenv

load_dotenv()

key = os.environ.get('NVIDIA_NIM_API_KEY', 'NOT SET')
print(f"\n{'='*50}")
print(f"API Key status: {'✅ SET' if key != 'NOT SET' else '❌ NOT SET'}")
print(f"Key starts with: {key[:12] if key != 'NOT SET' else 'N/A'}")
print(f"Key length: {len(key)} chars")
print(f"{'='*50}\n")

if key == 'NOT SET':
    print("❌ NVIDIA_NIM_API_KEY is not set in .env file!")
    print("   Open .env and set: NVIDIA_NIM_API_KEY=nvapi-xxxxx")
    exit(1)

url = "https://integrate.api.nvidia.com/v1/chat/completions"
data = json.dumps({
    "model": "meta/llama-3.1-70b-instruct",
    "messages": [{"role": "user", "content": "Reply with just the word: WORKING"}],
    "max_tokens": 10
}).encode('utf-8')

req = urllib.request.Request(url, data=data, method='POST')
req.add_header('Authorization', f'Bearer {key}')
req.add_header('Content-Type', 'application/json')
req.add_header('Accept', 'application/json')

print("Testing NVIDIA NIM API call...")
try:
    with urllib.request.urlopen(req, timeout=30) as response:
        result = json.loads(response.read().decode('utf-8'))
        content = result['choices'][0]['message']['content']
        print(f"✅ API TEST RESULT: {content}")
        print("\nNVIDIA NIM is working! Scorer should work fine.")
except urllib.error.HTTPError as e:
    body = e.read().decode('utf-8')
    print(f"❌ HTTP ERROR {e.code}: {body}")
    if e.code == 401:
        print("\n   Your API key is INVALID or EXPIRED.")
        print("   Get a new key at: https://build.nvidia.com/")
    elif e.code == 429:
        print("\n   Rate limited. Wait a minute and try again.")
    elif e.code == 402:
        print("\n   Your NVIDIA NIM credits are EXHAUSTED.")
        print("   Go to https://build.nvidia.com/ and check your usage.")
except Exception as e:
    print(f"❌ CONNECTION ERROR: {e}")
    print("   Check your internet connection.")

# Also check DB status
print("\n--- Database Status ---")
try:
    import sqlite3
    conn = sqlite3.connect('jobs.db')
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM jobs")
    total = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM jobs WHERE is_scored=1")
    scored = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM jobs WHERE is_referral=1")
    referral = c.fetchone()[0]
    c.execute("""SELECT company, COUNT(*) as cnt, SUM(is_referral) as ref
                 FROM jobs GROUP BY company ORDER BY cnt DESC LIMIT 20""")
    rows = c.fetchall()
    print(f"Total jobs: {total}")
    print(f"Scored jobs: {scored}")
    print(f"Referral jobs: {referral}")
    print("\nTop companies in DB:")
    for row in rows:
        print(f"  {row[0]}: {row[1]} jobs, {int(row[2] or 0)} referral")
    conn.close()
except Exception as e:
    print(f"DB error: {e}")
