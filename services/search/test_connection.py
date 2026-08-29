from database import client

result = client.query("SELECT 1")

print(result.result_rows)