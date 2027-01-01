from flask import Flask
from driver_module.app import driver_bp

app = Flask(__name__)
app.secret_key = "test-secret-key"
app.register_blueprint(driver_bp)

with app.test_client() as client:
    response = client.post(
        "/driver/login",
        json={
            "email": "driver01@test.com",
            "password": "Transit@2027#"
        }
    )

    print("Status Code:", response.status_code)
    print("Response:", response.get_json())