"""Diagnose the exact encoding state of admin.js."""
raw = open("frontend/admin.js", "rb").read()
# Find the Serverless emoji area
idx = raw.find(b"Serverless")
chunk = raw[idx:idx+30]
print("Raw bytes around Serverless:", chunk)
print("Hex:", chunk.hex())

# Try to decode as utf-8
try:
    decoded_utf8 = raw.decode("utf-8")
    print("File IS valid UTF-8")
    # Check if the emoji is correct
    idx2 = decoded_utf8.find("Serverless")
    print("Serverless context:", repr(decoded_utf8[idx2:idx2+25]))
except UnicodeDecodeError as e:
    print("File is NOT valid UTF-8:", e)
    # Try latin-1
    decoded_latin1 = raw.decode("latin-1")
    idx2 = decoded_latin1.find("Serverless")
    print("Latin-1 context:", repr(decoded_latin1[idx2:idx2+25]))
    # Try re-encoding
    try:
        re_decoded = decoded_latin1.encode("latin-1").decode("utf-8")
        idx3 = re_decoded.find("Serverless")
        print("Re-decoded context:", repr(re_decoded[idx3:idx3+25]))
    except Exception as e2:
        print("Re-decode failed:", e2)

open("_diagnose_result.txt", "w").write("done")
