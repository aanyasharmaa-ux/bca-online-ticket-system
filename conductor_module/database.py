
import mysql.connector

def get_db_connection():
    connection = mysql.connector.connect(
        host="gateway01.ap-northeast-1.prod.aws.tidbcloud.com",
        port=4000,
        user="yv23JPqakpQ2uab.root",
        password="FD60iCHgBbh3DyOE",
        database="bus_ticket",
        ssl_ca=r"C:\Users\Vashi\Downloads\isrgrootx1.pem"
    )

    return connection
