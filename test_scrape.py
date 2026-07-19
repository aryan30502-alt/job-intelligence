from scraper import run_general_scrape

print("=======================================")
print("  Starting 10-combo debug scrape...    ")
print("  Please wait 10-30 seconds.           ")
print("  Do not copy output until you see     ")
print("  the final DEBUG SCRAPE REPORT!       ")
print("=======================================")

try:
    run_general_scrape(168)
except Exception as e:
    print(f"\nCRITICAL FAILURE: {e}")

print("\n--- Done! ---")
