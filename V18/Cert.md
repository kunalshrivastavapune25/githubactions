Yes, you can do it all yourself. One correction first: **the client never uses a CSR.**

- A CSR is only the request you give AWS to get a certificate. Nobody installs it.
- The client needs three things: **private key + certificate + chain**.
- A CSR is always made from a private key. So if you make the CSR, you also make the key, and you send the client the **key**, not the CSR.

**Your steps**

1. Generate the key and CSR. Copy the subject from the current client cert. In Git Bash, put `MSYS_NO_PATHCONV=1` in front of the command.
   ```bash
   openssl req -new -newkey rsa:2048 -noenc \
     -keyout test_client.key -out csr.csr \
     -subj "/DC=com/DC=testtescoinsurance/OU=tst/CN=security-test"
   ```
2. Issue the cert in CloudShell (Security Prod). For `<ISSUING_CA_ARN>`, use `…/e3869edf-6d34-45ae-accf-b8bd544c9954` if you extend the existing CAs, or the Issuing CA 02 ARN if you create new ones.
   ```bash
   CERT_ARN=$(aws acm-pca issue-certificate --region eu-west-1 \
     --certificate-authority-arn <ISSUING_CA_ARN> \
     --csr fileb://csr.csr --signing-algorithm SHA256WITHRSA \
     --template-arn arn:aws:acm-pca:::template/EndEntityClientAuthCertificate/V1 \
     --validity Value=365,Type=DAYS --query CertificateArn --output text)
   aws acm-pca wait certificate-issued --region eu-west-1 \
     --certificate-authority-arn <ISSUING_CA_ARN> --certificate-arn "$CERT_ARN"
   ```
3. Download the cert and chain:
   ```bash
   aws acm-pca get-certificate --region eu-west-1 --certificate-authority-arn <ISSUING_CA_ARN> \
     --certificate-arn "$CERT_ARN" --query Certificate --output text > signed_certificate.pem
   aws acm-pca get-certificate --region eu-west-1 --certificate-authority-arn <ISSUING_CA_ARN> \
     --certificate-arn "$CERT_ARN" --query CertificateChain --output text > certificate_chain.pem
   ```
4. Check that the key matches the cert. The two MD5 values must be the same.
   ```bash
   openssl x509 -noout -modulus -in signed_certificate.pem | openssl md5
   openssl rsa  -noout -modulus -in test_client.key        | openssl md5
   ```
5. Put the key, cert and chain into one password-protected file (it asks for a password):
   ```bash
   openssl pkcs12 -export -inkey test_client.key -in signed_certificate.pem \
     -certfile certificate_chain.pem -out test_client.p12
   ```
6. Send `test_client.p12` through a secure share, and send the password by a different channel (phone or Teams). **Don't send the CSR.**
7. Once the client confirms, delete your copies of `test_client.key` and `test_client.p12`. Keep `csr.csr`; it isn't secret.

I tested steps 1, 4, 5 and the client's extraction commands below on a mock certificate chain. The key and cert matched, and the extracted chain came out in the right order (client → Issuing CA → Root CA).

**Message for the client (copy and paste)**

> **Subject: New testtescoinsurance.com client certificate: replace before 31/12**
>
> Your new certificate is in `test_client.p12`, which contains the certificate, private key and chain. The password will come separately. There's no CSR for you to install or replace.
>
> 1. Install it:
>    - **Windows/IIS:** double-click `test_client.p12`, choose Local Machine, then the Personal store, and enter the password. Point your application to the new certificate.
>    - **Java:** use `test_client.p12` as your keystore (type PKCS12) with the password.
>    - **Linux / nginx / curl:**
>      `openssl pkcs12 -in test_client.p12 -nocerts -nodes -out test_client.key`
>      `openssl pkcs12 -in test_client.p12 -nokeys -out test_client_full_chain.pem`
>      `chmod 600 test_client.key`, then point your config at these two files.
> 2. Switch from the old certificate to the new one once Chris Taggart gives the go-ahead.
> 3. Test: `curl --cert test_client_full_chain.pem --key test_client.key https://<endpoint>`
> 4. Finish before 31/12. The old certificate stops working that day.
> 5. Remove the old certificate and key, and reply with your test result.
>
> If the .p12 won't import on an older system, ask us for a "legacy" version.

**When can you give the go-ahead (step 2)?**
- If you extend the existing CAs (option B), straight away. The CA keys don't change, so ProofID's current trust store should already accept the new cert. Ask the client to test against ProofID first.
- If you create new CAs (option A), only after ProofID confirms they've added the new CA certs.

**Tip:** keep `csr.csr`. At next year's renewal you can issue a new cert from it without involving the client at all. They keep the same key and only swap the certificate, so there's nothing secret to send.
