import nodemailer from "nodemailer";

export async function sendPasswordReset(to: string, url: string): Promise<void> {
  const host = process.env.SMTP_HOST;
  const from = process.env.SMTP_FROM;
  if (!host || !from) {
    throw new Error("Password reset email is not configured");
  }
  const port = Number(process.env.SMTP_PORT ?? "587");
  const user = process.env.SMTP_USER;
  const pass = process.env.SMTP_PASSWORD;
  const transport = nodemailer.createTransport({
    host,
    port,
    secure: port === 465,
    auth: user && pass ? { user, pass } : undefined,
  });
  await transport.sendMail({
    from,
    to,
    subject: "Reset your DukaanMitra password",
    text: `Use this link to reset your password: ${url}`,
  });
}
