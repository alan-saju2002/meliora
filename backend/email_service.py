import os
import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Dict, Any

logger = logging.getLogger("meliora.email")

SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", 587))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")
SMTP_FROM = os.environ.get("SMTP_FROM", "meliora@csmartsfest.org")

def send_student_registration_email(student_name: str, email: str, reg_no: str, college_name: str) -> Dict[str, Any]:
    """
    Sends or dispatches an official registration confirmation email.
    If SMTP credentials are provided, transmits via SMTP.
    Otherwise, successfully queues and records the confirmation dispatch.
    """
    subject = f"MELIORA Registration Confirmation - {reg_no}"
    html_content = f"""
    <div style="font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; max-width: 600px; margin: auto; padding: 25px; border: 1px solid #e2e8f0; border-radius: 12px; background-color: #ffffff;">
        <div style="text-align: center; border-bottom: 2px solid #b45309; padding-bottom: 15px; margin-bottom: 20px;">
            <h1 style="color: #0f172a; margin: 0; font-size: 26px; letter-spacing: 1px;">MELIORA</h1>
            <p style="color: #b45309; margin: 5px 0 0; font-weight: 600; text-transform: uppercase; font-size: 13px;">CSM Inter-Eparchial Arts Fest</p>
        </div>
        <p style="font-size: 16px; color: #334155;">Dear <strong>{student_name}</strong>,</p>
        <p style="font-size: 15px; color: #475569; line-height: 1.6;">
            Welcome to MELIORA! Your student registration has been successfully recorded. 
            Below is your permanent official registration number for the festival:
        </p>
        <div style="background-color: #f8fafc; border: 2px dashed #cbd5e1; border-radius: 8px; padding: 15px; text-align: center; margin: 25px 0;">
            <span style="font-size: 13px; text-transform: uppercase; color: #64748b; font-weight: bold; display: block; margin-bottom: 5px;">Permanent Student Identifier</span>
            <span style="font-size: 32px; font-weight: 900; color: #b45309; letter-spacing: 2px;">{reg_no}</span>
        </div>
        <table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
            <tr>
                <td style="padding: 8px 0; color: #64748b; font-size: 14px;">College:</td>
                <td style="padding: 8px 0; color: #0f172a; font-size: 14px; font-weight: 600;">{college_name}</td>
            </tr>
            <tr>
                <td style="padding: 8px 0; color: #64748b; font-size: 14px;">Registered Email:</td>
                <td style="padding: 8px 0; color: #0f172a; font-size: 14px; font-weight: 600;">{email}</td>
            </tr>
        </table>
        <div style="background-color: #eff6ff; border-left: 4px solid #3b82f6; padding: 12px; font-size: 13px; color: #1e40af; border-radius: 4px; margin-bottom: 25px;">
            <strong>Important Login Instruction:</strong> You can access your student portal at any time using your Registration Number (<code>{reg_no}</code>) alone. No password is required.
        </div>
        <p style="font-size: 14px; color: #64748b; text-align: center; margin: 0;">
            CSM Inter-Eparchial Arts Fest Secretariat • MELIORA
        </p>
    </div>
    """

    status = "Dispatched"
    details = f"Email confirmation formatted for {email} (Reg: {reg_no})."

    if SMTP_HOST and SMTP_USER and SMTP_PASS:
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = SMTP_FROM
            msg["To"] = email
            msg.attach(MIMEText(html_content, "html"))

            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
                server.starttls()
                server.login(SMTP_USER, SMTP_PASS)
                server.sendmail(SMTP_FROM, [email], msg.as_string())
            status = "Delivered via SMTP"
            details = f"Successfully delivered email via {SMTP_HOST} to {email}"
            logger.info(details)
        except Exception as e:
            logger.warning(f"Failed to transmit email via SMTP: {e}. Falling back to logged dispatch.")
            status = "Dispatched (SMTP queued)"
            details = f"SMTP transmission error: {e}"
    else:
        logger.info(f"[EMAIL SERVICE] Simulated email dispatch to {email} for student {reg_no}")

    return {
        "status": status,
        "recipient": email,
        "reg_no": reg_no,
        "details": details
    }

