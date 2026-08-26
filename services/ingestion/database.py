import clickhouse_connect

client = clickhouse_connect.get_client(
    host="localhost",
    port=8123,
    username="soc_admin",
    password="soc_pass",
    database="soc"
)