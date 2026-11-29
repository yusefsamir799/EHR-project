"""Optional: create a confirmed demo doctor with fictional patients.  python seed_demo.py"""

from werkzeug.security import generate_password_hash
import app as A

with A.app.app_context():
    d = A.db()
    if not d.execute("SELECT 1 FROM doctors WHERE username='dr.demo'").fetchone():
        c = d.execute(
            "INSERT INTO doctors(username,email,full_name,specialty,password_hash,confirmed,created_at) VALUES(?,?,?,?,?,1,?)",
            (
                "dr.demo",
                "demo@example.com",
                "Demo Doctor",
                "General practice",
                generate_password_hash("Demo-Pass-2026!"),
                A.now(),
            ),
        )
        did = c.lastrowid
        rows = [
            (
                "Anna",
                "Schneider",
                "1984-03-12",
                "Female",
                "+49 851 000111",
                "A123456789",
                "Type 2 diabetes since 2019. Appendectomy 2001.",
                "Metformin 500 mg 1-0-1",
                "Penicillin",
                "Influenza,Tetanus,COVID-19",
                "HbA1c 6.8 % (2026-10-02)",
                68.5,
                168,
                128,
                82,
                74,
                "Quarterly check-up, 2 x consultation",
                "paid",
            ),
            (
                "Markus",
                "Huber",
                "1957-11-30",
                "Male",
                "+49 8561 000222",
                "B987654321",
                "Hypertension. Former smoker (20 pack-years).",
                "Ramipril 5 mg 1-0-0\nAmlodipine 5 mg 0-0-1",
                "NSAIDs,Latex",
                "Influenza,Pneumococcal,Tetanus",
                "LDL 142 mg/dl, creatinine 1.0 mg/dl",
                92,
                179,
                148,
                94,
                80,
                "ECG + consultation",
                "open",
            ),
            (
                "Leila",
                "Hassan",
                "2001-07-04",
                "Female",
                "+49 170 000333",
                "C555000111",
                "Seasonal allergic rhinitis.",
                "Cetirizine 10 mg as needed",
                "Pollen",
                "MMR,Hepatitis B,HPV",
                "",
                57,
                165,
                112,
                70,
                68,
                "Consultation",
                "insurance",
            ),
        ]
        for r in rows:
            d.execute(
                "INSERT INTO patients(doctor_id,first_name,last_name,dob,gender,phone,insurance_no,medical_history,medications,allergies,immunizations,lab_results,weight_kg,height_cm,bp_sys,bp_dia,heart_rate,billing_info,billing_status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (did,) + r + (A.now(), A.now()),
            )
        d.commit()
    print("Demo doctor: dr.demo / Demo-Pass-2026!")
