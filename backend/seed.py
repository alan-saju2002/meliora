import sqlite3
from .config import DB_PATH
from .database import get_db_connection, init_db, get_next_registration_number, log_audit
from .auth import hash_password
from .qr_service import generate_qr_token
from .scoring import compute_points_for_result, get_active_scoring_config

def seed_database():
    """Seeds the database with essential initial data for the CSM Inter-Eparchial Arts Fest."""
    init_db()
    conn = get_db_connection()

    with conn:
        cursor = conn.cursor()

        # 1. Colleges (Official Catholic Students Movement Institutions)
        colleges_data = [
            ("ALPH", "Alphonsa College, Pala", "Pala", "alphonsa@csm.org", "9400273445"),
            ("AJCE", "Amal Jyothi College of Engineering (Autonomous), Kanjirappally", "Kanjirappally", "amaljyothi@csm.org", "9605956545"),
            ("ACC", "Assumption College (Autonomous), Changanassery", "Changanassery", "assumption@csm.org", "9446982547"),
            ("BCM", "BCM College, Kottayam", "Kottayam", "bcm@csm.org", "7403527064"),
            ("BKCW", "Bishop Kurialacherry College for Women, Amalagiri", "Amalagiri", "bkcollege@csm.org", "9947218272"),
            ("BVMC", "Bishop Vayalil Memorial Holy Cross College (BVM Holy Cross College), Cherpunkal", "Cherpunkal", "bvm@csm.org", "9048285188"),
            ("DMC", "Deva Matha College (Autonomous), Kuravilangad", "Kuravilangad", "devamatha@csm.org", "8078172848"),
            ("JPMA", "John Paul Memorial Arts & Science College, Labbakkada, Kattappana", "Kattappana", "jpmarts@csm.org", "9074589360"),
            ("JPMB", "John Paul Memorial B.Ed. College, Labbakkada, Kattappana", "Kattappana", "jpmbed@csm.org", "9961307607"),
            ("MAC", "Mar Augusthinose College, Ramapuram", "Ramapuram", "augusthinose@csm.org", "7356830127"),
            ("MGCA", "Mar Gregorios College of Arts and Science, Punnapra, Alappuzha", "Alappuzha", "gregorios@csm.org", "6282594308"),
            ("MCK", "Marian College Kuttikkanam (Autonomous)", "Kuttikkanam", "marian@csm.org", "7594971001"),
            ("NCT", "Newman College, Thodupuzha", "Thodupuzha", "newman@csm.org", "8848774002"),
            ("NCM", "Nirmala College (Autonomous), Muvattupuzha", "Muvattupuzha", "nirmala@csm.org", "8903875057"),
            ("SAC", "St. Aloysius College, Edathua", "Edathua", "aloysius@csm.org", "9961581502"),
            ("SBC", "St. Berchmans College (Autonomous), Changanassery", "Changanassery", "sbcollege@csm.org", "8547625625"),
            ("SDC", "St. Dominic’s College, Kanjirappally", "Kanjirappally", "dominics@csm.org", "9446980035"),
            ("SGC", "St. George’s College, Aruvithura", "Aruvithura", "georges@csm.org", "9496116595"),
            ("SJBE", "St. John the Baptist College of Education, Nedumkunnam", "Nedumkunnam", "stjohns@csm.org", "8907254220"),
            ("SJCC", "St. Joseph College of Communication (SJCC), Media Village, Changanassery", "Changanassery", "sjcc@csm.org", "9645607825"),
            ("SJCM", "St. Joseph’s College (Autonomous), Moolamattom", "Moolamattom", "josephsmoola@csm.org", "8281550716"),
            ("SJCET", "St. Joseph’s College of Engineering & Technology (Autonomous), Palai", "Palai", "sjcet@csm.org", "8075573679"),
            ("STCTE", "St. Thomas College of Teacher Education, Pala", "Pala", "stcte@csm.org", "9447599631"),
            ("STCP", "St. Thomas College, Palai (Autonomous)", "Palai", "stthomas@csm.org", "9745253166")
        ]

        cursor.executemany("""
            INSERT OR IGNORE INTO colleges (code, name, city, contact_email, contact_phone)
            VALUES (?, ?, ?, ?, ?);
        """, colleges_data)

        # 2. Master User
        cursor.execute("SELECT id FROM master_users WHERE username = 'csm2027';")
        if not cursor.fetchone():
            cursor.execute("SELECT id FROM master_users WHERE username IN ('123', 'master') ORDER BY id ASC LIMIT 1;")
            old_master = cursor.fetchone()
            if old_master:
                cursor.execute("""
                    UPDATE master_users 
                    SET username = 'csm2027', password_hash = ?
                    WHERE id = ?;
                """, (hash_password("@Csm2027"), old_master[0]))
            else:
                cursor.execute("""
                    INSERT INTO master_users (username, password_hash, full_name, role, is_active)
                    VALUES ('csm2027', ?, 'Fr Dr Kuriakose Kappiliparampil', 'master', 1);
                """, (hash_password("@Csm2027"),))

        # 3. Admin Users
        admins = [
            ("admin1", "Admin@Meliora2026", "Literary Fest Secretariat (Assumption College)"),
            ("admin2", "Admin@Meliora2026", "Arts Fest Secretariat (St Thomas College)")
        ]
        for u, p, name in admins:
            cursor.execute("SELECT id FROM admin_users WHERE username = ?;", (u,))
            if not cursor.fetchone():
                cursor.execute("""
                    INSERT INTO admin_users (username, password_hash, full_name, role, is_active)
                    VALUES (?, ?, ?, 'admin', 1);
                """, (u, hash_password(p), name))

        # 3b. Default Stage Volunteer User (if no volunteer exists yet)
        cursor.execute("SELECT id FROM admin_users WHERE role = 'volunteer' LIMIT 1;")
        if not cursor.fetchone():
            cursor.execute("SELECT id FROM admin_users WHERE username = 'volunteer1';")
            if not cursor.fetchone():
                cursor.execute("""
                    INSERT INTO admin_users (username, password_hash, full_name, role, college_id, is_active)
                    VALUES ('volunteer1', ?, 'Stage Volunteer Desk', 'volunteer', NULL, 1);
                """, (hash_password("Volunteer@2027"),))

        # 4. Event Categories
        categories = [
            ("literary", "Literary Fest – Day 1 (Assumption College Changanassery)", 1, "Oratory, compositions, poetry, script writing and drawing."),
            ("arts", "Arts Fest – Day 2 (St Thomas College Palai)", 2, "Performing arts, speech, music, monoact, and group events.")
        ]
        cursor.executemany("""
            INSERT OR IGNORE INTO event_categories (code, name, day_number, description)
            VALUES (?, ?, ?, ?);
        """, categories)

        # 5. Events (From Official MELIORA 2K26 Brochures)
        events_data = [
            # Literary Fest (Day 1 - 2026-01-10 @ Assumption College Changanassery)
            ("LIT-01", "Katharachana (Short Story Writing)", "literary", "individual",
             "Story writing in English or Malayalam based on St. Matthew chapters 25 & 26.",
             "1. Maximum 5 pages.\n2. Importance to narrative style, language, and atmospheric setting.\n3. Topic given 5 mins before based on scripture.",
             "Duration: 1.5 Hours. Ruled paper provided. Venue: Assumption College Changanassery Autonomous.", "2026-01-10", "09:30 AM", "Assumption College Changanassery", 30.0, 1, "open"),

            ("LIT-02", "Kavitha (Poem Writing)", "literary", "individual",
             "Poem writing in English or Malayalam based on St. Luke ch. 15 & St. Mark ch. 4.",
             "1. Maximum 50 lines.\n2. Importance to rhythm, diction, and emotion.",
             "Duration: 1.5 Hours. Venue: Assumption College Changanassery Autonomous.", "2026-01-10", "09:30 AM", "Assumption College Changanassery", 30.0, 1, "open"),

            ("LIT-03", "Upanyasam (Essay Writing)", "literary", "individual",
             "Essay writing in English or Malayalam based on St. John chapters 6 & 7.",
             "1. Maximum 10 pages.\n2. Importance to knowledge, presentation, reference, and organization of facts.",
             "Duration: 1.5 Hours. Venue: Assumption College Changanassery Autonomous.", "2026-01-10", "09:30 AM", "Assumption College Changanassery", 30.0, 1, "open"),

            ("LIT-04", "Chalachithra Niroopanam (Film Review)", "literary", "individual",
             "Film review based on short film screened during the competition.",
             "1. Maximum 10 pages.\n2. Review must consider acting, editing, direction, theme, BGM, and visual communication.",
             "Duration: 1.5 Hours. Film screened at start of event. Venue: Assumption College Changanassery Autonomous.", "2026-01-10", "09:30 AM", "Assumption College Changanassery", 30.0, 1, "open"),

            ("LIT-05", "Thirakkatha (Screenplay Writing)", "literary", "individual",
             "Screenplay writing for a 7-minute short film reflecting Christian values.",
             "1. Maximum 12 pages.\n2. Screenplay for a 7-minute short film.\n3. Focus on cinematic visual language and possibilities.",
             "Duration: 1.5 Hours. Venue: Assumption College Changanassery Autonomous.", "2026-01-10", "09:30 AM", "Assumption College Changanassery", 30.0, 1, "open"),

            ("LIT-06", "Pencil Drawing", "literary", "individual",
             "Pencil drawing based on a scripture portion given at the time of competition.",
             "1. Stamped drawing sheet provided.\n2. Comprehensive thematic representation and imagination.",
             "Duration: 1.5 Hours. Bring own drawing pencils. Venue: Assumption College Changanassery Autonomous.", "2026-01-10", "09:30 AM", "Assumption College Changanassery", 30.0, 1, "open"),

            # Arts Fest Single Items (Day 2 - 2026-01-17 @ St Thomas College Palai)
            ("ART-01", "Prasangam (Elocution)", "arts", "individual",
             "Speech competition in Malayalam & English.",
             "1. Duration: 5 minutes.\n2. Topic given 5 minutes before the competition.\n3. Judged on stage confidence, diction, language, content, flow, and voice modulation.",
             "Report 15 mins prior. Venue: St Thomas College Palai Autonomous.", "2026-01-17", "09:30 AM", "St Thomas College Palai", 30.0, 1, "open"),

            ("ART-02", "Lalithaganam (Light Music Solo)", "arts", "individual",
             "Solo light music vocal rendering for boys and girls.",
             "1. Duration: 5 minutes.\n2. Film and classical songs not permitted; semi-classical allowed.\n3. Judged on pitch, rhythm, expression, and literary purity.",
             "Shruthi box permitted. Venue: St Thomas College Palai Autonomous.", "2026-01-17", "09:30 AM", "St Thomas College Palai", 30.0, 1, "open"),

            ("ART-03", "Monoact", "arts", "individual",
             "Solo performance depicting an incident or story through various characters, voices, and emotions.",
             "1. Duration: 5 minutes.\n2. Must uphold moral values.\n3. Slander or objectionable remarks strictly prohibited.",
             "Venue: St Thomas College Palai Autonomous.", "2026-01-17", "09:30 AM", "St Thomas College Palai", 30.0, 1, "open"),

            ("ART-04", "Kavitha Parayanam (Poetry Recitation)", "arts", "individual",
             "Recitation of selected poetry in Malayalam or English from Kattakkayam Cheriyan Mappila, Sr. Mary Benigna, or Pravithanam P. M. Devasia.",
             "1. Duration: 6 minutes.\n2. Must be from specified poets.\n3. Judged on language, expression, rhythm, and interpretation.",
             "Venue: St Thomas College Palai Autonomous.", "2026-01-17", "09:30 AM", "St Thomas College Palai", 30.0, 1, "open"),

            ("ART-05", "Bible Parayanam (Scripture Reading)", "arts", "individual",
             "Scripture reading from the Holy Gospels provided at competition time.",
             "1. Reading portion from Gospels given on the spot.\n2. Judged on reverence, precision, pronunciation, and presentation grace.",
             "Venue: St Thomas College Palai Autonomous.", "2026-01-17", "09:30 AM", "St Thomas College Palai", 30.0, 1, "open"),

            # Arts Fest Group Items (Day 2 - 2026-01-17 @ St Thomas College Palai)
            ("GRP-01", "CSM Anthem", "arts", "group",
             "Choral performance of the official Catholic Students Movement anthem.",
             "1. Team size: 7 members (mixed boys & girls permitted).\n2. Minimum 5 and maximum 7 singing on stage.\n3. Duration: 6 minutes.",
             "Venue: St Thomas College Palai Autonomous. Judged on pitch, rhythm, harmony, and diction.", "2026-01-17", "11:00 AM", "St Thomas College Palai", 100.0, 7, "open"),

            ("GRP-02", "Margamkali (Women Only)", "arts", "group",
             "Traditional Christian cultural dance performance for female students around a Nilavilakku.",
             "1. Team size: 7 girls strictly (1 singing, 6 dancing).\n2. Duration: 10 minutes.\n3. Traditional costume (Chatta, Mundu, Kavani) required.\n4. Elathalam permitted for rhythm; no other instruments or BGM.",
             "Nilavilakku provided by organizers. Venue: St Thomas College Palai Autonomous.", "2026-01-17", "01:30 PM", "St Thomas College Palai", 100.0, 7, "open"),

            ("GRP-03", "Mime", "arts", "group",
             "Thematic non-verbal theatrical performance promoting moral values.",
             "1. Team size: 3 to 12 members (mixed boys and girls permitted).\n2. Duration: 10 minutes.\n3. Must reflect high moral values.",
             "Audio track on pen drive. Venue: St Thomas College Palai Autonomous.", "2026-01-17", "02:45 PM", "St Thomas College Palai", 100.0, 12, "open"),

            ("GRP-04", "Sanghaganam (Group Song)", "arts", "group",
             "Group choral rendering of devotional or cultural song.",
             "1. Team size: 7 members (mixed boys & girls).\n2. Minimum 5, maximum 7 singing.\n3. Duration: 6 minutes.\n4. Karaoke permitted (must bring own track). Semi-classical permitted; no film/classical.",
             "Venue: St Thomas College Palai Autonomous.", "2026-01-17", "04:00 PM", "St Thomas College Palai", 100.0, 7, "open")
        ]

        for ev in events_data:
            cursor.execute("""
                INSERT OR IGNORE INTO events 
                (event_code, name, fest_category, item_type, description, rules, instructions, 
                 event_date, event_time, venue, fee, max_team_size, registration_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, ev)

        # 6. Support Contacts (Direct from MELIORA 2K26 Brochures)
        contacts = [
            ("Prof. Dr Thomas V Mathew", "Teacher Coordinator (St. Thomas College Palai)", "+91 97451 80355", "thomas@stcp.ac.in", "08:00 AM - 08:00 PM", 1),
            ("Dr Jesly Jacob", "Teacher Coordinator (Assumption College Changanassery)", "+91 94469 82547", "jesly@assumptioncollege.edu.in", "08:00 AM - 08:00 PM", 2),
            ("Mr. Siju Joseph", "Teacher Coordinator", "+91 97452 53166", "siju@csmartsfest.org", "09:00 AM - 06:00 PM", 3),
            ("Dr Babu Jose", "Teacher Coordinator", "+91 94466 80107", "babu@csmartsfest.org", "09:00 AM - 06:00 PM", 4),
            ("Dr Renny A George", "Teacher Coordinator", "+91 80781 72848", "renny@csmartsfest.org", "09:00 AM - 06:00 PM", 5),
            ("Fr Dr Kuriakose Kappiliparampil", "Festival Director & Patron", "+91 94951 88517", "patron@csmartsfest.org", "24/7 Helpline", 6),
            ("Alan Saju", "Student General Convener", "+91 97440 18162", "alan@csmartsfest.org", "24/7 Queries", 7),
            ("Josin Cherian", "Student Registration Desk", "+91 85903 32157", "josin@csmartsfest.org", "08:00 AM - 10:00 PM", 8),
            ("Aleeta Joseph", "Student Public Relations", "+91 85900 19401", "aleeta@csmartsfest.org", "08:00 AM - 10:00 PM", 9),
            ("Cyril Cyriac Raju", "Student Technical Support", "+91 62827 10330", "cyril@csmartsfest.org", "08:00 AM - 10:00 PM", 10),
            ("Jithu Vinod", "Student Logistics Desk", "+91 89219 08172", "jithu@csmartsfest.org", "08:00 AM - 10:00 PM", 11)
        ]
        cursor.execute("SELECT COUNT(*) FROM support_contacts;")
        if cursor.fetchone()[0] == 0:
            cursor.executemany("""
                INSERT INTO support_contacts (name, role, phone, email, available_hours, display_order)
                VALUES (?, ?, ?, ?, ?, ?);
            """, contacts)

        # 7. Check if initial demo students need to be seeded (A101 through A106)
        cursor.execute("SELECT COUNT(*) FROM students;")
        if cursor.fetchone()[0] == 0:
            sample_students = [
                ("Mathew Jacob", "+91 98950 11111", "Male", 1, "mathew.jacob@example.com"),
                ("Ann Mary George", "+91 98950 22222", "Female", 1, "ann.mary@example.com"),
                ("Sebin Kurian", "+91 98950 33333", "Male", 2, "sebin.kurian@example.com"),
                ("Riya Rose Varghese", "+91 98950 44444", "Female", 2, "riya.rose@example.com"),
                ("Antony Joseph", "+91 98950 55555", "Male", 3, "antony.j@example.com"),
                ("Teresa Sunny", "+91 98950 66666", "Female", 3, "teresa.s@example.com")
            ]
            for name, phone, gender, cid, email in sample_students:
                reg_no = get_next_registration_number(conn)
                cursor.execute("""
                    INSERT INTO students (reg_no, name, phone, gender, college_id, email, status)
                    VALUES (?, ?, ?, ?, ?, ?, 'active');
                """, (reg_no, name, phone, gender, cid, email))

    conn.close()
    print("MELIORA Database seeded successfully.")

if __name__ == "__main__":
    seed_database()

