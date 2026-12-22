# CHG0035999: today's steps (Tue 22 Dec)

The order to work in today, with what each step does and why. Every command runs in **AWS CloudShell, eu-west-1**:
- **A** = Security account `119810927880`
- **B** = Network tst `762649987860`

The full reference (template, fallbacks, messages) stays in `README-testtescoinsurance-CA-renewal.md`.

---

## 1. Raise PIM and send two quick questions: do this first

**What:** Raise PIM for A and B. At the same time, ask:
- **Chris:** what time is the change window?
- **The testing team (Tapaswini, Radu, Christian):** do you use, or plan to use, a client certificate from *testtescoinsurance.com Issuing CA 01* against ProofID or the CloudFront test endpoint?

**Why:**
- You have no standing admin access, and PIM only works in working hours.
- ProofID's real question was whether the CA is still used. If no one says "not used", go ahead: the change is approved and harmless.

**Answers (22 Dec):**
- 15:40, Christian: there's a live connection to **ProofID SIT**, so the CA counts as used: **go ahead**. Radu is on leave.
- 15:52, Christian: he has asked ProofID whether that connection uses a client certificate, and will come back to you. This doesn't block the change; it only decides whether step 11 needs a second client cert.

## 2. Set the variables (A)

**What:** Defines the names and ARNs used below. Paste this again whenever CloudShell reconnects.

**Why:** It keeps every command short and stops a wrong ARN slipping in.

```bash
export AWS_REGION=eu-west-1
export STACK=proofid-sec-tst-privateca-stack
export ISSUING_ARN="arn:aws:acm-pca:eu-west-1:119810927880:certificate-authority/e3869edf-6d34-45ae-accf-b8bd544c9954"
export ROOT_ARN=$(aws cloudformation describe-stack-resource --stack-name $STACK --region $AWS_REGION \
  --logical-resource-id RootCA --query StackResourceDetail.PhysicalResourceId --output text)
export CLIENT_DAYS=365                              # client cert validity, unless Chris says otherwise
export MTLS_URL="https://<test-mtls-endpoint>/"     # fill in
mkdir -p ~/chg0035999 && cd ~/chg0035999
echo "ROOT_ARN=$ROOT_ARN"
```

## 3. Save the current state (A)

**What:** Checks the stack is healthy, then saves the current template and both current CA certificates.

**Why:**
- It's your backup and change evidence.
- The old certs are needed later to prove the renewed ones keep the same keys (step 8).

```bash
aws cloudformation describe-stacks --stack-name $STACK --region $AWS_REGION --query 'Stacks[0].StackStatus' --output text
aws cloudformation get-template --stack-name $STACK --region $AWS_REGION --query TemplateBody --output text > stack_before.yaml
aws acm-pca get-certificate-authority-certificate --region $AWS_REGION \
  --certificate-authority-arn "$ROOT_ARN" --query Certificate --output text > root_ca_old.pem
aws acm-pca get-certificate-authority-certificate --region $AWS_REGION \
  --certificate-authority-arn "$ISSUING_ARN" --query Certificate --output text > issuing_ca_old.pem
```

The status must be `CREATE_COMPLETE` or `UPDATE_COMPLETE`. If it isn't, stop and fix that first.

## 4. Confirm it's the certificate ProofID asked about (A)

**What:** Compares your Issuing CA 01 serial number with the one in ProofID's email.

**Why:** Their ticket title says "Issuing CA 02". This proves you're renewing the right CA.

```bash
want=c61e92882139ff8ef0448a385f511ae9
have=$(openssl x509 -in issuing_ca_old.pem -noout -serial | cut -d= -f2 | tr 'A-F' 'a-f' | sed 's/^0*//')
if [ "$have" = "$want" ]; then echo "MATCH"; else echo "NO MATCH ($have): check with Chris"; fi
```

## 5. Change the template in Git

**What:** In `proofid-sec-tst-privateca-stack.yaml`, change only the two `Validity` blocks. Then commit, raise the PR and merge. **Don't run the pipeline yet.**

**Why:**
- The renewal happens through IaC.
- A new validity makes CloudFormation issue new CA certificates from the **same** CAs and keys.
- `DependsOn: RootCAActivation` is already in the template, so the root is renewed first. That's why one pipeline run is enough.

```yaml
# RootCACertificate
      Validity:
        Type: YEARS
        Value: 25        # was DAYS 365

# IssuingCACertificate
      Validity:
        Type: YEARS
        Value: 15        # was DAYS 364
```

## 6. Create the client key and CSR (A)

**What:**
1. Read the subject of the existing client cert.
2. Set `CLIENT_SUBJECT` to it in slash form. For example, `subject=DC = com, DC = testtescoinsurance, OU = tst, CN = security-test` becomes `/DC=com/DC=testtescoinsurance/OU=tst/CN=security-test`.
3. Generate a new key and CSR with the same subject.

**Why:**
- The current client certs end by 31/12 along with the CA, so the testing team needs a new one.
- The same subject means nothing else has to change on their side.
- You can do this while the PR is being reviewed.

```bash
aws acm-pca get-certificate --region $AWS_REGION --certificate-authority-arn "$ISSUING_ARN" \
  --certificate-arn "$ISSUING_ARN/certificate/2812b518b87078ce66704bdf2b8c0b0f" \
  --query Certificate --output text | openssl x509 -noout -subject
export CLIENT_SUBJECT="/DC=com/DC=testtescoinsurance/OU=tst/CN=security-test"   # adjust to the output above
umask 077
openssl req -new -newkey rsa:2048 -noenc -keyout test_client.key -out csr.csr -subj "$CLIENT_SUBJECT"
openssl req -in csr.csr -noout -verify -subject      # expect "verify OK"
```

If the ProofID SIT connection turns out to use a client cert with a **different subject**, repeat steps 6 and 11 with that subject. No pipeline is needed for that.

## 7. Pipeline run 1: create and check the change set (A)

**What:** Run new-pipeline for the stack. It stops after creating the change set. List the change set's rows.

**Why:** This is the safety gate. It proves the update renews only the certificates and doesn't replace the CAs, which would mean new keys and new ARNs.

```bash
aws cloudformation list-change-sets --stack-name $STACK --region $AWS_REGION \
  --query 'Summaries[].[ChangeSetName,Status,CreationTime]' --output table
export CS="<ChangeSetName>"
aws cloudformation describe-change-set --stack-name $STACK --region $AWS_REGION --change-set-name "$CS" \
  --query 'Changes[].ResourceChange.[LogicalResourceId,ResourceType,Action,Replacement]' --output table
```

Execute only if it shows **exactly these 4 rows**:

| Logical ID | Action | Replacement |
|---|---|---|
| RootCACertificate | Modify | True |
| RootCAActivation | Modify | False |
| IssuingCACertificate | Modify | True |
| IssuingCAActivation | Modify | False |

Anything else (`RootCA`, `IssuingCA`, or an Activation with `True`/`Conditional`): **don't execute**; delete the change set.

## 8. Execute, then verify (A)

**What:** Execute the change set in the console (keep *Roll back all stack resources*). Wait for it to finish, then download and check the renewed CA certificates.

**Why:**
- This is the actual renewal.
- The checks prove that:
  - both CAs are `ACTIVE`;
  - the dates are new (root about 2051, issuing about 2041);
  - the keys are unchanged, because the old and renewed MD5 match.

```bash
aws cloudformation wait stack-update-complete --stack-name $STACK --region $AWS_REGION && echo "UPDATE_COMPLETE"
for a in "$ROOT_ARN" "$ISSUING_ARN"; do
  aws acm-pca describe-certificate-authority --region $AWS_REGION --certificate-authority-arn "$a" \
    --query 'CertificateAuthority.[Type,Status,NotAfter]' --output text
done
aws acm-pca get-certificate-authority-certificate --region $AWS_REGION \
  --certificate-authority-arn "$ROOT_ARN" --query Certificate --output text > root_ca_renewed.pem
aws acm-pca get-certificate-authority-certificate --region $AWS_REGION \
  --certificate-authority-arn "$ISSUING_ARN" --query Certificate --output text > issuing_ca_renewed.pem
openssl verify -CAfile root_ca_renewed.pem issuing_ca_renewed.pem
for f in root_ca_old.pem root_ca_renewed.pem issuing_ca_old.pem issuing_ca_renewed.pem; do
  printf "%-24s" $f; openssl x509 -noout -modulus -in $f | openssl md5
done
for f in root_ca_renewed.pem issuing_ca_renewed.pem; do
  openssl x509 -in $f -noout -subject -serial -enddate -fingerprint -sha256; echo
done
```

If the update fails, CloudFormation rolls back to the current certificates. The quick way out is the console: Private CA → Root CA 01 → **Actions → Install CA certificate** (25 years), then Issuing CA 01 (parent Root CA 01, 15 years, path length 0).

## 9. Send the renewed CA certs to Chris, for ProofID (A)

**What:** Zip the two renewed certificates and download the zip (Actions → Download file, `/home/cloudshell-user/chg0035999/ca_renewed.zip`). Attach it to **email 1** (end of this file). Send it to Chris, copying Christian, who is already talking to ProofID, so it reaches Blaine (ticket RE-593181). The email carries:
- the new serial numbers, end dates and SHA-256 fingerprints from step 8;
- a request to **replace Issuing CA 01** (and the root, if they hold it) in **DEV, SIT and PPE** before 31/12, **SIT first**, since that's where the live connection is;
- the answer to their question: "Yes, Tesco has an active connection to ProofID SIT. We've renewed the CA so it keeps working; which client presents the certificate is being confirmed."

**Why:** ProofID trusts this intermediate, and their copy expires on 31/12. They need the most time, so send this first.

```bash
zip ca_renewed.zip root_ca_renewed.pem issuing_ca_renewed.pem
```

## 10. Trust store (B): only if it holds the CA 01 certs

**What:** Using your trust store pipeline, replace the old *Root CA 01* and *Issuing CA 01* certificates with `root_ca_renewed.pem` and `issuing_ca_renewed.pem`.

**Why:**
- The CloudFront test endpoint must trust the renewed CA.
- **Replace, don't add:** the names are the same, so keeping both just leaves duplicates.
- Make sure the pipeline also refreshes the CloudFront trust store. CloudFront reads the S3 file only when the trust store is created or updated, so check that its last-modified time is today.

## 11. Issue the client certificate and package it (A)

**What:**
1. Issue the client cert from the renewed Issuing CA, download it with its chain, and verify it.
2. Bundle the key, cert and chain into a password-protected `.p12`.
3. Zip it and attach it to **email 2** (end of this file), to Tapaswini and Christian, copying Chris. Radu is on leave.
4. Send the `.p12` password separately, in a one-to-one Teams chat. Not the group chat: it includes people outside your organisation.
5. If ProofID says the SIT connection uses a cert with a different subject, issue one for it too (see the note under step 6).

**Why:**
- This is the certificate the testing team uses from now on.
- The `.p12` keeps the private key protected in transit.

```bash
CERT_ARN=$(aws acm-pca issue-certificate --region $AWS_REGION \
  --certificate-authority-arn "$ISSUING_ARN" --csr fileb://csr.csr --signing-algorithm SHA256WITHRSA \
  --template-arn arn:aws:acm-pca:::template/EndEntityClientAuthCertificate/V1 \
  --validity Value=$CLIENT_DAYS,Type=DAYS --query CertificateArn --output text); echo "$CERT_ARN"
aws acm-pca wait certificate-issued --region $AWS_REGION --certificate-authority-arn "$ISSUING_ARN" --certificate-arn "$CERT_ARN"
aws acm-pca get-certificate --region $AWS_REGION --certificate-authority-arn "$ISSUING_ARN" \
  --certificate-arn "$CERT_ARN" --query Certificate --output text > signed_certificate.pem
aws acm-pca get-certificate --region $AWS_REGION --certificate-authority-arn "$ISSUING_ARN" \
  --certificate-arn "$CERT_ARN" --query CertificateChain --output text > certificate_chain.pem
cat signed_certificate.pem certificate_chain.pem > test_client_full_chain.pem
openssl verify -CAfile root_ca_renewed.pem -untrusted issuing_ca_renewed.pem signed_certificate.pem   # OK
openssl pkcs12 -export -inkey test_client.key -in signed_certificate.pem \
  -certfile certificate_chain.pem -name "testtescoinsurance-client" -out test_client.p12             # asks for a password
zip test_client.zip test_client.p12
```

## 12. Test (A)

**What:** Call the CloudFront test endpoint with the new client cert.

**Why:** It proves, end to end, that the renewed chain is accepted, before the testing team relies on it. Any HTTP status code means the TLS handshake passed.

```bash
curl -sS -o /dev/null -w 'new cert: %{http_code}\n' --cert test_client_full_chain.pem --key test_client.key "$MTLS_URL"
```

## 13. Close out

**What:**
1. Add the evidence to CHG0035999: the change set rows, `UPDATE_COMPLETE`, the new CA dates and fingerprints, `CERT_ARN`, and the test result.
2. Once the testing team confirms receipt, delete the private key copies:
   `shred -u test_client.key test_client.p12 test_client.zip`
3. Hand over to Nitin. Two things must be done before 31/12 or the SIT connection breaks:
   - **ProofID** confirms the renewed CA is loaded in SIT (and DEV/PPE). Escalate on 29/12 if not.
   - **The SIT connection's client cert:** Christian has asked ProofID whether it uses one (22 Dec). If it does, replace it, repeating steps 6 and 11 with its subject.

**Why:**
- The change record must show what was done.
- No stray private keys should be left in CloudShell.
- The old certificates expire on 31/12 while you're away, so someone must own the follow-up.

---

## Draft emails

Fill in the `<…>` parts from the step 8 and step 11 output before sending.

### Email 1: renewed CA certificates for ProofID (step 9)

**To:** Chris Taggart · **Cc:** Christian Welsh, Nitin · **Attach:** `ca_renewed.zip`

> **Subject:** CHG0035999: renewed testtescoinsurance.com CA certificates for ProofID (RE-593181)
>
> Hi Chris,
>
> The testtescoinsurance.com CA certificates have been renewed under CHG0035999. The names and keys are unchanged; only the serial numbers and dates are new. As Ryan is on leave, could you please pass the attached certificates to Blaine at ProofID on ticket RE-593181?
>
> Attached (ca_renewed.zip):
> - issuing_ca_renewed.pem: testtescoinsurance.com Issuing CA 01 (Test Only), serial <serial>, valid to <date>, SHA-256 fingerprint <fingerprint>
> - root_ca_renewed.pem: testtescoinsurance.com Root CA 01 (Test Only), serial <serial>, valid to <date>, SHA-256 fingerprint <fingerprint>
>
> The answer to ProofID's question: yes, the CA is in use. Tesco has an active connection to ProofID SIT, so we've renewed it rather than retire it.
>
> Please ask ProofID to:
> 1. replace the current Issuing CA 01 certificate (serial 00c61e92882139ff8ef0448a385f511ae9, expiring 31/12/26) with the renewed one in DEV, SIT and PPE, starting with SIT, and the root too if they hold it;
> 2. do this before 31/12 and confirm once it's in place.
>
> Christian has also asked ProofID whether the SIT connection uses a client certificate. If it does, we'll issue a replacement before 31/12.
>
> I'm on leave from 25 to 29 December; Nitin Sharma will pick up any follow-up.
>
> Thanks,
> Kunal

### Email 2: new client certificate for the testing team (step 11)

**To:** Tapaswini Beura, Christian Welsh · **Cc:** Chris Taggart · **Attach:** `test_client.zip` · **Password:** separately, in a one-to-one Teams chat

> **Subject:** New testtescoinsurance.com client certificate (CHG0035999): install before 31/12
>
> Hi Tapaswini, Christian,
>
> Under CHG0035999, attached is a new client certificate issued from the renewed testtescoinsurance.com Issuing CA 01.
>
> - test_client.zip contains test_client.p12: the certificate, its private key and the chain, protected by a password. I'll send you the password separately on Teams.
> - Subject: <subject>; valid to <date>.
> - There's no CSR for you to use or install.
>
> To install it:
> - Windows/IIS: double-click test_client.p12, choose Local Machine, then the Personal store, and enter the password. Point the application to the new certificate.
> - Java: use test_client.p12 as the keystore (type PKCS12) with the password.
> - Linux, nginx or curl: extract the files with
>   `openssl pkcs12 -in test_client.p12 -nocerts -nodes -out test_client.key`
>   `openssl pkcs12 -in test_client.p12 -nokeys -out test_client_full_chain.pem`
>   then point your configuration at both files.
>
> Please test it against ProofID SIT, then switch before 31/12, when the current certificate stops working. If your SIT connection uses a certificate with a different subject, let me know and I'll issue one for it. If the .p12 won't import on an older system, I can send a compatible version.
>
> I'm on leave from 25 to 29 December; Nitin Sharma will help with anything in the meantime.
>
> Thanks,
> Kunal
