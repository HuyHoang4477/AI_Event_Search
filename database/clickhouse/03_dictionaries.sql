-- Tu dien tra cuu: cong -> ten dich vu.
-- Dung DUY NHAT mot cho: dua vao prompt cua Data Agent, de AI biet cong 22
-- la ssh ma khong phai doan.
--
-- KHONG dung dictionary nay trong materialized view. Dictionary nguon
-- CLICKHOUSE ket noi lai vao may chu bang tai khoan `default`, ma khi
-- docker-compose dat CLICKHOUSE_USER=soc_admin thi `default` bi vo hieu hoa
-- -> moi cau INSERT vao bang chinh deu hong voi loi Authentication failed.
-- Da vap phai va da kiem chung.

TRUNCATE TABLE IF EXISTS soc.port_service;

INSERT INTO soc.port_service (port, name) VALUES
    (21,  'ftp'),    (22,  'ssh'),    (23,  'telnet'), (25,  'smtp'),
    (53,  'dns'),    (80,  'http'),   (110, 'pop3'),   (135, 'msrpc'),
    (139, 'netbios'),(143, 'imap'),   (389, 'ldap'),   (443, 'https'),
    (445, 'smb'),    (465, 'smtps'),  (587, 'submission'), (636, 'ldaps'),
    (993, 'imaps'),  (995, 'pop3s'),  (1433,'mssql'),  (1521,'oracle'),
    (3306,'mysql'),  (3389,'rdp'),    (5432,'postgres'),(5900,'vnc'),
    (5985,'winrm'),  (5986,'winrm'),  (6379,'redis'),  (8080,'http-alt'),
    (8443,'https-alt'),(9200,'elasticsearch'),(27017,'mongodb');

CREATE DICTIONARY IF NOT EXISTS soc.port_service_dict
(
    port UInt16,
    name String
)
PRIMARY KEY port
SOURCE(CLICKHOUSE(TABLE 'port_service' DB 'soc'))
LAYOUT(FLAT())
LIFETIME(MIN 600 MAX 900);
