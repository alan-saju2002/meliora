import sqlite3
import os

def update_festival_settings():
    db_path = os.path.join(os.path.dirname(__file__), '..', 'meliora.db')
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.execute("""
        UPDATE festival_settings 
        SET upi_id = 'meliora.artsfest@csmbank', 
            account_name = 'CSM Inter-Eparchial Arts Fest', 
            official_qr_image = '/static/images/default_qr.svg' 
        WHERE id = 1;
    """)
    conn.commit()

    c.execute("SELECT id, name, event_code, fest_category, item_type, fee, event_date, venue FROM events ORDER BY event_code;")
    events = c.fetchall()
    print(f"Total events verified: {len(events)}")
    for ev in events:
        print(f"[{ev[2]}] {ev[1]} ({ev[3]} - {ev[4]}): Fee = ₹{ev[5]} | Date: {ev[6]} | Venue: {ev[7]}")

    c.execute("SELECT id, upi_id, official_qr_image FROM festival_settings WHERE id = 1;")
    settings = c.fetchone()
    print(f"Settings: UPI={settings[1]}, QR={settings[2]}")
    conn.close()

if __name__ == '__main__':
    update_festival_settings()

