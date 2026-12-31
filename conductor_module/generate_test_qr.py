import qrcode
import secrets
import os

# Generate a 64-character test token
qr_token = secrets.token_hex(32)

# Create QR code
qr = qrcode.make(qr_token)

# Save QR image
os.makedirs("static/qr", exist_ok=True)
qr.save("static/qr/test_pass.png")

print("Test QR generated successfully!")
print("QR Token:", qr_token)