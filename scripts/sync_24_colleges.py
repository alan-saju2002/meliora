import sqlite3
from pathlib import Path

colleges_data = [
    (1, 'ALPH', 'Alphonsa College, Pala', 'Pala', 'alphonsa@csm.org', '9400273445'),
    (2, 'AJCE', 'Amal Jyothi College of Engineering (Autonomous), Kanjirappally', 'Kanjirappally', 'amaljyothi@csm.org', '9605956545'),
    (3, 'ACC', 'Assumption College (Autonomous), Changanassery', 'Changanassery', 'assumption@csm.org', '9446982547'),
    (4, 'BCM', 'BCM College, Kottayam', 'Kottayam', 'bcm@csm.org', '7403527064'),
    (5, 'BKCW', 'Bishop Kurialacherry College for Women, Amalagiri', 'Amalagiri', 'bkcollege@csm.org', '9947218272'),
    (6, 'BVMC', 'Bishop Vayalil Memorial Holy Cross College (BVM Holy Cross College), Cherpunkal', 'Cherpunkal', 'bvm@csm.org', '9048285188'),
    (7, 'DMC', 'Deva Matha College (Autonomous), Kuravilangad', 'Kuravilangad', 'devamatha@csm.org', '8078172848'),
    (8, 'JPMA', 'John Paul Memorial Arts & Science College, Labbakkada, Kattappana', 'Kattappana', 'jpmarts@csm.org', '9074589360'),
    (9, 'JPMB', 'John Paul Memorial B.Ed. College, Labbakkada, Kattappana', 'Kattappana', 'jpmbed@csm.org', '9961307607'),
    (10, 'MAC', 'Mar Augusthinose College, Ramapuram', 'Ramapuram', 'augusthinose@csm.org', '7356830127'),
    (11, 'MGCA', 'Mar Gregorios College of Arts and Science, Punnapra, Alappuzha', 'Alappuzha', 'gregorios@csm.org', '6282594308'),
    (12, 'MCK', 'Marian College Kuttikkanam (Autonomous)', 'Kuttikkanam', 'marian@csm.org', '7594971001'),
    (13, 'NCT', 'Newman College, Thodupuzha', 'Thodupuzha', 'newman@csm.org', '8848774002'),
    (14, 'NCM', 'Nirmala College (Autonomous), Muvattupuzha', 'Muvattupuzha', 'nirmala@csm.org', '8903875057'),
    (15, 'SAC', 'St. Aloysius College, Edathua', 'Edathua', 'aloysius@csm.org', '9961581502'),
    (16, 'SBC', 'St. Berchmans College (Autonomous), Changanassery', 'Changanassery', 'sbcollege@csm.org', '8547625625'),
    (17, 'SDC', 'St. Dominic’s College, Kanjirappally', 'Kanjirappally', 'dominics@csm.org', '9446980035'),
    (18, 'SGC', 'St. George’s College, Aruvithura', 'Aruvithura', 'georges@csm.org', '9496116595'),
    (19, 'SJBE', 'St. John the Baptist College of Education, Nedumkunnam', 'Nedumkunnam', 'stjohns@csm.org', '8907254220'),
    (20, 'SJCC', 'St. Joseph College of Communication (SJCC), Media Village, Changanassery', 'Changanassery', 'sjcc@csm.org', '9645607825'),
    (21, 'SJCM', 'St. Joseph’s College (Autonomous), Moolamattom', 'Moolamattom', 'josephsmoola@csm.org', '8281550716'),
    (22, 'SJCET', 'St. Joseph’s College of Engineering & Technology (Autonomous), Palai', 'Palai', 'sjcet@csm.org', '8075573679'),
    (23, 'STCTE', 'St. Thomas College of Teacher Education, Pala', 'Pala', 'stcte@csm.org', '9447599631'),
    (24, 'STCP', 'St. Thomas College, Palai (Autonomous)', 'Palai', 'stthomas@csm.org', '9745253166')
]

db_path = Path(__file__).resolve().parent.parent / "meliora.db"
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

cursor.execute("PRAGMA foreign_keys = OFF;")
cursor.execute("UPDATE students SET college_id = 1;")
cursor.execute("UPDATE students SET college_id = 2 WHERE reg_no = 'A103';")
cursor.execute("UPDATE individual_registrations SET college_id = 1;")
cursor.execute("DELETE FROM colleges;")
try:
    cursor.execute("DELETE FROM sqlite_sequence WHERE name = 'colleges';")
except Exception:
    pass

cursor.executemany("""
    INSERT INTO colleges (id, code, name, city, contact_email, contact_phone)
    VALUES (?, ?, ?, ?, ?, ?);
""", colleges_data)

conn.commit()
cursor.execute("PRAGMA foreign_keys = ON;")

cursor.execute("SELECT count(*) FROM colleges;")
cnt = cursor.fetchone()[0]
print(f"Total colleges count: {cnt}")
assert cnt == 24, f"Expected 24 colleges, got {cnt}"

cursor.execute("SELECT id, code, name FROM colleges ORDER BY id;")
for r in cursor.fetchall():
    print(f"[{r[0]}] {r[1]} - {r[2]}")

conn.close()
