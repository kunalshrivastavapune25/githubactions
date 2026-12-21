# testtescoinsurance.com CA renewal (CHG0035999): final README

Prepared Mon 21 Dec 2026 for the change on Tue 22 Dec. This single file **replaces v1 and v2**.

Every command runs in **AWS CloudShell, eu-west-1**; OpenSSL 3.5.8 is confirmed there.

| | |
|---|---|
| **Change** | CHG0035999 (expedited). Tue 22 Dec 2026, window time to be confirmed |
| **Approval** | Zaman Uddin (Tesco IMS), 21 Dec 2026, in Nick Pattinson's absence |
| **What** | Renew **Root CA 01 (25 years)** and **Issuing CA 01 (15 years)** through the existing stack. Same CAs, keys, ARNs and names. |
| **Deadline** | **31 Dec 2026**: the current CA certificates expire |
| **CloudShell A** | Production Security Infrastructure `119810927880`: stack `proofid-sec-tst-privateca-stack`, both CAs, client cert |
| **CloudShell B** | Network tst `762649987860`: `s3://inf-tst-762649987860-cf-truststore-01/truststore.pem` and the CloudFront trust store |

---

## 1. At a glance

### Pipeline runs: 2 in total

| Run | Pipeline | What it does | Step |
|---|---|---|---|
| **1** | CloudFormation pipeline (new-pipeline: drift check, then change set) | Updates `proofid-sec-tst-privateca-stack`: renews the root, then the issuing CA, in **one** update | W1–W2 |
| **2** | Trust store pipeline | Swaps the 2 CA certificates in the test trust store | W5 |

- **One run is enough for the CA stack.** The template already makes the issuing certificate wait for the root (`DependsOn: RootCAActivation`).
- The client certificate needs **no pipeline**; it's issued by CLI in CloudShell A.
- Run a pipeline again only to fix the template, or once for each extra trust store (PPE/INT) that also holds this CA (P5).

### What changes

| Item | Result |
|---|---|
| Root CA 01 / Issuing CA 01 | New certificates (25 / 15 years). Same CA, key, ARN and name. |
| RAM share, ARNs, stack outputs | No change |
| Current client certs | Keep working until they expire (31/12 at the latest) |
| IMS trust store | 2 old CA certs replaced by the 2 renewed ones; count unchanged |
| ProofID trust store | Same swap, done by ProofID through Chris, **before 31/12** |
| Client cert | New one needed |
| January clean-up | None |

---

## 2. Code change

### 2.1 The only change: two `Validity` blocks

```diff
--- proofid-sec-tst-privateca-stack.yaml (current)
+++ proofid-sec-tst-privateca-stack.yaml (updated)
@@ -44,9 +44,9 @@
       CertificateSigningRequest: !GetAtt RootCA.CertificateSigningRequest
       SigningAlgorithm: SHA256WITHRSA
       TemplateArn: !Sub "arn:${AWS::Partition}:acm-pca:::template/RootCACertificate/V1"
-      Validity:
-        Type: DAYS
-        Value: 365
+      Validity:                # CHG0035999 (22/12/2026): renewed for 25 years (was DAYS 365)
+        Type: YEARS
+        Value: 25
 
   RootCAActivation:
     Type: AWS::ACMPCA::CertificateAuthorityActivation
@@ -87,9 +87,9 @@
       CertificateSigningRequest: !GetAtt IssuingCA.CertificateSigningRequest  
       SigningAlgorithm: SHA256WITHRSA
       TemplateArn: !Sub "arn:${AWS::Partition}:acm-pca:::template/SubordinateCACertificate_PathLen0/V1"
-      Validity:
-        Type: DAYS
-        Value: 364
+      Validity:                # CHG0035999 (22/12/2026): renewed for 15 years (was DAYS 364)
+        Type: YEARS
+        Value: 15
     DependsOn:
       - RootCAActivation   
 
```

### 2.2 Why nothing else changes

- `IssuingCACertificate` already has `DependsOn: RootCAActivation`, so the root is renewed **before** the issuing certificate is requested. AWS rejects a certificate that would outlive its issuer.
- `IssuingCAActivation` takes its chain from `RootCACertificate.Certificate`, so it picks up the renewed root by itself.
- `RootCA`, `IssuingCA` and `IssuingCAPermissionForACM` are untouched, so the CAs, keys and ARNs stay the same.
- The ACM permission on the issuing CA is another reason to renew rather than replace. AWS says that when ACM issues and renews certificates from a CA, the CA's certificate must be reissued to extend its life.
- The outputs have no exports, and the parameters (`Environment=tst`, `Project=proofid`) and description are unchanged.

Checked: the updated YAML parses, and only `RootCACertificate` and `IssuingCACertificate` differ from your current template.

### 2.3 Full updated template

Save as `proofid-sec-tst-privateca-stack.yaml` in the IaC repo, in this account's folder (`sec-infra`, if that is the Production Security Infrastructure account):

```yaml
AWSTemplateFormatVersion: '2010-09-09'
Description: >
  ROOT CA and an ISSUING CA in for proofId sign mTLS certs,
  - Root CN: testtescoinsurance.com Root CA 01 
  - Issuing CN: testtescoinsurance.com Issuing CA 01 

Parameters:
  Environment:
    Type: String
    Default: tst
  Project:
    Type: String
    Default: proofid

Resources:

  RootCA:
    Type: AWS::ACMPCA::CertificateAuthority
    Properties:
      Type: ROOT
      UsageMode: GENERAL_PURPOSE
      KeyAlgorithm: RSA_2048
      SigningAlgorithm: SHA256WITHRSA
      Subject:
        Country: GB
        Organization: "Tesco Personal Finance Limited"
        OrganizationalUnit: "Test"
        CommonName: "testtescoinsurance.com Root CA 01 (Test Only)"
      RevocationConfiguration:
        CrlConfiguration:
          Enabled: false
        OcspConfiguration:
          Enabled: false
      Tags:
        - Key: Name
          Value: !Sub "${Project}-${Environment}-sec-Root-CA"
        - Key: Environment
          Value: !Ref Environment

  RootCACertificate:
    Type: AWS::ACMPCA::Certificate
    Properties:
      CertificateAuthorityArn: !Ref RootCA
      CertificateSigningRequest: !GetAtt RootCA.CertificateSigningRequest
      SigningAlgorithm: SHA256WITHRSA
      TemplateArn: !Sub "arn:${AWS::Partition}:acm-pca:::template/RootCACertificate/V1"
      Validity:                # CHG0035999 (22/12/2026): renewed for 25 years (was DAYS 365)
        Type: YEARS
        Value: 25

  RootCAActivation:
    Type: AWS::ACMPCA::CertificateAuthorityActivation
    Properties:
      CertificateAuthorityArn: !Ref RootCA
      Certificate: !GetAtt RootCACertificate.Certificate
      Status: ACTIVE


  IssuingCA:
    Type: AWS::ACMPCA::CertificateAuthority
    Properties:
      Type: SUBORDINATE
      UsageMode: GENERAL_PURPOSE
      KeyAlgorithm: RSA_2048
      SigningAlgorithm: SHA256WITHRSA
      Subject:
        Country: GB
        Organization: "Tesco Personal Finance Limited"
        OrganizationalUnit: "Test"
        CommonName: "testtescoinsurance.com Issuing CA 01 (Test Only)"
      RevocationConfiguration:
        CrlConfiguration:
          Enabled: false
        OcspConfiguration:
          Enabled: false
      Tags:
        - Key: Name
          Value: !Sub "${Project}-${Environment}-sec-Issuing-CA"
        - Key: Environment
          Value: !Ref Environment

 
  IssuingCACertificate:
    Type: AWS::ACMPCA::Certificate
    Properties:
      CertificateAuthorityArn: !Ref RootCA                
      CertificateSigningRequest: !GetAtt IssuingCA.CertificateSigningRequest  
      SigningAlgorithm: SHA256WITHRSA
      TemplateArn: !Sub "arn:${AWS::Partition}:acm-pca:::template/SubordinateCACertificate_PathLen0/V1"
      Validity:                # CHG0035999 (22/12/2026): renewed for 15 years (was DAYS 364)
        Type: YEARS
        Value: 15
    DependsOn:
      - RootCAActivation   


  IssuingCAActivation:
    Type: AWS::ACMPCA::CertificateAuthorityActivation
    Properties:
      CertificateAuthorityArn: !Ref IssuingCA
      Certificate: !GetAtt IssuingCACertificate.Certificate
      CertificateChain: !GetAtt RootCACertificate.Certificate
      Status: ACTIVE


  IssuingCAPermissionForACM:
    Type: AWS::ACMPCA::Permission
    Properties:
      CertificateAuthorityArn: !Ref IssuingCA
      Principal: "acm.amazonaws.com"
      Actions:
        - IssueCertificate
        - GetCertificate
        - ListPermissions
      SourceAccount: !Ref AWS::AccountId
    DependsOn:
      - IssuingCAActivation

Outputs:
  RootCAArn:
    Description: ARN of the Root Private CA
    Value: !Ref RootCA
  IssuingCAArn:
    Description: ARN of the Issuing (Subordinate) Private CA
    Value: !Ref IssuingCA
```

---

## 3. CloudShell setup

### 3.1 Variables

CloudShell clears variables when a session ends but keeps files in your home folder. Paste these again after every reconnect.

**CloudShell A: Security account `119810927880`, eu-west-1**

```bash
export AWS_REGION=eu-west-1
export STACK=proofid-sec-tst-privateca-stack
export ISSUING_ARN="arn:aws:acm-pca:eu-west-1:119810927880:certificate-authority/e3869edf-6d34-45ae-accf-b8bd544c9954"
export ROOT_ARN=$(aws cloudformation describe-stack-resource --stack-name $STACK --region $AWS_REGION \
  --logical-resource-id RootCA --query StackResourceDetail.PhysicalResourceId --output text)
export CLIENT_SUBJECT="/DC=com/DC=testtescoinsurance/OU=tst/CN=security-test"   # confirm in P4
export CLIENT_DAYS=365                                                           # confirm with Chris
export MTLS_URL="https://<test-mtls-endpoint>/"                                  # fill in
mkdir -p ~/chg0035999 && cd ~/chg0035999
echo "ROOT_ARN=$ROOT_ARN"
# must print the same ARN as ISSUING_ARN:
aws cloudformation describe-stack-resource --stack-name $STACK --region $AWS_REGION \
  --logical-resource-id IssuingCA --query StackResourceDetail.PhysicalResourceId --output text
```

**CloudShell B: Network tst `762649987860`, eu-west-1**

```bash
export TS_BUCKET=inf-tst-762649987860-cf-truststore-01
export TS_KEY=truststore.pem
export TS_ID="<test trust store Id, from P5>"
mkdir -p ~/chg0035999 && cd ~/chg0035999
```

**Helpers: paste in both CloudShells**

```bash
show_bundle() {
  local d; d=$(mktemp -d)
  awk -v d="$d" '/BEGIN CERT/{n++} n{print > (d "/c" sprintf("%03d", n) ".pem")}' "$1"
  for c in "$d"/c*.pem; do openssl x509 -in "$c" -noout -subject -enddate; done
  echo "Total certs: $(grep -c 'BEGIN CERTIFICATE' "$1")"; rm -rf "$d"
}
fp_list() {
  local d; d=$(mktemp -d)
  awk -v d="$d" '/BEGIN CERT/{n++} n{print > (d "/c" sprintf("%03d", n) ".pem")}' "$1"
  for c in "$d"/c*.pem; do openssl x509 -in "$c" -noout -fingerprint -sha256; done | sort; rm -rf "$d"
}
```

`show_bundle` lists every certificate in a PEM bundle. `fp_list` lists their SHA-256 fingerprints, so two bundles can be compared regardless of formatting or line endings.

### 3.2 Moving files

- **`.pem` text files from A to B:**
  1. In A, run `cat file.pem` and copy everything from the first `-----BEGIN` line to the last `-----END CERTIFICATE-----` line.
  2. In B, run `cat > file.pem`, paste, press Enter, then Ctrl+D.
  3. Run `openssl x509 -in file.pem -noout -fingerprint -sha256` in **both** CloudShells; the outputs must match.
- **Downloads** (attachments, `.p12`): zip the files first (this also helps if your virtual desktop blocks downloads). Then use **Actions → Download file** with the path `/home/cloudshell-user/chg0035999/<file>.zip`.
- **Uploads:** Actions → Upload file. The file lands in your home folder; move it with `mv ~/<file> ~/chg0035999/`.

---

## 4. Before the window

**P1. Access.** Raise PIM for the Security account (A) and Network tst (B). PIM can only be raised in working hours.

**P2. Save the current state** (A):

```bash
aws cloudformation describe-stacks --stack-name $STACK --region $AWS_REGION \
  --query 'Stacks[0].StackStatus' --output text
aws cloudformation get-template --stack-name $STACK --region $AWS_REGION \
  --query TemplateBody --output text > stack_before.yaml
grep -n -A2 'Validity:' stack_before.yaml
for a in "$ROOT_ARN" "$ISSUING_ARN"; do
  aws acm-pca describe-certificate-authority --region $AWS_REGION --certificate-authority-arn "$a" \
    --query 'CertificateAuthority.[Type,Status,NotAfter]' --output text
done
aws acm-pca get-certificate-authority-certificate --region $AWS_REGION \
  --certificate-authority-arn "$ROOT_ARN" --query Certificate --output text > root_ca_old.pem
aws acm-pca get-certificate-authority-certificate --region $AWS_REGION \
  --certificate-authority-arn "$ISSUING_ARN" --query Certificate --output text > issuing_ca_old.pem
```

Expect:
- stack status `CREATE_COMPLETE` or `UPDATE_COMPLETE`;
- `DAYS 365` and `DAYS 364` in the Validity output;
- both CAs `ACTIVE`, with `NotAfter` around 31/12/2026.

If the stack status is anything else (`…FAILED`, `…ROLLBACK…`), stop and sort that out first.

**P3. Template in Git** (GitHub web UI):
1. Create a branch.
2. Open the template file in the account folder (or use **Add file → Create new file** if it isn't in Git yet).
3. Use the pencil icon to edit, select all, and paste section 2.3.
4. Commit, raise the PR, and merge after review.

**Don't run the pipeline yet.**

**P4. Client key and CSR** (A)

1. Read the subject of the existing client cert:

   ```bash
   aws acm-pca get-certificate --region $AWS_REGION --certificate-authority-arn "$ISSUING_ARN" \
     --certificate-arn "$ISSUING_ARN/certificate/2812b518b87078ce66704bdf2b8c0b0f" \
     --query Certificate --output text | openssl x509 -noout -subject -enddate
   ```

   Rewrite the subject in slash form and set `CLIENT_SUBJECT` to it. For example, `subject=DC = com, DC = testtescoinsurance, OU = tst, CN = security-test` becomes `/DC=com/DC=testtescoinsurance/OU=tst/CN=security-test`.

2. Generate the key and CSR:

   ```bash
   umask 077
   openssl req -new -newkey rsa:2048 -noenc -keyout test_client.key -out csr.csr -subj "$CLIENT_SUBJECT"
   openssl req -in csr.csr -noout -verify -subject        # expect "verify OK" and your subject
   ```

   *Alternative:* upload the old `csr.csr` to reuse the client's existing key. Then skip the key steps in W7 and send only `test_client_full_chain.pem`, which contains no secret.

**P5. Trust store state** (B)

```bash
aws s3 cp s3://$TS_BUCKET/$TS_KEY truststore_before.pem
show_bundle truststore_before.pem
aws s3api get-bucket-location --bucket $TS_BUCKET --output text           # "None" means us-east-1
aws cloudfront list-trust-stores \
  --query 'TrustStoreList[].{Id:Id,Name:Name,Certs:NumberOfCaCertificates,Status:Status,Modified:LastModifiedTime}' \
  --output table
```

- The bundle must list `testtescoinsurance.com Root CA 01 (Test Only)` and `… Issuing CA 01 (Test Only)`.
- Set `TS_ID`, and note `Certs` and `Modified`.
- If the PPE or INT trust stores might also hold this CA, run `show_bundle` on their bucket file from that account's CloudShell. If they do hold it, repeat W5 there.

**P6. Optional baseline** (A). Only if you have the old test key and full chain:

```bash
curl -sS -o /dev/null -w 'old cert: %{http_code}\n' --cert old_full_chain.pem --key old_client.key "$MTLS_URL"
```

---

## 5. Change window: Tue 22 Dec

**W1. Pipeline run 1** (new-pipeline, this stack, the updated template). It stops after creating the change set. Review it (A):

```bash
aws cloudformation list-change-sets --stack-name $STACK --region $AWS_REGION \
  --query 'Summaries[].[ChangeSetName,Status,ExecutionStatus,CreationTime]' --output table
export CS="<ChangeSetName>"
aws cloudformation describe-change-set --stack-name $STACK --region $AWS_REGION --change-set-name "$CS" \
  --query 'Changes[].ResourceChange.[LogicalResourceId,ResourceType,Action,Replacement]' --output table
```

It must show **exactly these 4 rows**:

| Logical ID | Type | Action | Replacement |
|---|---|---|---|
| RootCACertificate | AWS::ACMPCA::Certificate | Modify | **True** |
| RootCAActivation | AWS::ACMPCA::CertificateAuthorityActivation | Modify | **False** |
| IssuingCACertificate | AWS::ACMPCA::Certificate | Modify | **True** |
| IssuingCAActivation | AWS::ACMPCA::CertificateAuthorityActivation | Modify | **False** |

**Stop: don't execute, and delete the change set,** if:
- `RootCA` or `IssuingCA` appears (that would mean new CAs, keys and ARNs);
- an Activation shows `True` or `Conditional`. Removing an activation disables its CA;
- any other row appears.

If the pipeline's drift check blocks the run, create the change set from the console instead: stack → **Stack actions → Create change set for current stack → Replace current template** → upload the file → keep the parameters → create it, then do the same review.

**W2. Execute.** In the console: stack → **Change sets** → `$CS` → **Execute change set**, keeping *Roll back all stack resources*. (CLI alternative: `aws cloudformation execute-change-set --stack-name $STACK --change-set-name "$CS" --region $AWS_REGION`.)

```bash
aws cloudformation wait stack-update-complete --stack-name $STACK --region $AWS_REGION && echo "UPDATE_COMPLETE"
```

Expected event order: RootCACertificate (new) → RootCAActivation → IssuingCACertificate (new) → IssuingCAActivation → clean-up of the two old certificate resources. The clean-up doesn't revoke anything.

**W3. Verify** (A):

```bash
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
  openssl x509 -in $f -noout -subject -enddate -fingerprint -sha256; echo
done
cat root_ca_renewed.pem issuing_ca_renewed.pem > testtescoinsurance-ca-bundle-renewed.pem
```

Expect:
- ROOT `ACTIVE` with `NotAfter` around Dec 2051; SUBORDINATE `ACTIVE` around Dec 2041;
- `issuing_ca_renewed.pem: OK`;
- the old and renewed MD5 identical for each CA (same key);
- the subjects unchanged (`… CA 01 (Test Only)`).

**W4. Send the renewed CA certs to Chris for ProofID: now.** Use message 8.1. Prepare the attachment (A):

```bash
zip ca_renewed.zip root_ca_renewed.pem issuing_ca_renewed.pem testtescoinsurance-ca-bundle-renewed.pem
```

Download `/home/cloudshell-user/chg0035999/ca_renewed.zip`, and copy the two SHA-256 fingerprints from W3 into the email.

**W5. Trust store** (B)

1. Copy `root_ca_renewed.pem` and `issuing_ca_renewed.pem` from A to B (section 3.2). Check the fingerprints match W3.
2. Swap only the two `testtescoinsurance.com … CA 01` certificates:

   ```bash
   d=$(mktemp -d)
   awk -v d="$d" '/BEGIN CERT/{n++} n{print > (d "/c" sprintf("%03d", n) ".pem")}' truststore_before.pem
   : > truststore_built.pem
   for c in "$d"/c*.pem; do
     if openssl x509 -in "$c" -noout -subject | grep -q 'testtescoinsurance.com \(Root\|Issuing\) CA 01'; then
       echo "removed: $(openssl x509 -in "$c" -noout -subject)"
     else
       openssl x509 -in "$c" >> truststore_built.pem
     fi
   done
   rm -rf "$d"
   cat root_ca_renewed.pem issuing_ca_renewed.pem >> truststore_built.pem
   grep -c 'BEGIN CERTIFICATE' truststore_before.pem truststore_built.pem     # same count
   show_bundle truststore_built.pem                                             # renewed dates for the two CA 01 certs
   ```

   It must print exactly **2** `removed:` lines, and both counts must be the same.
3. **Git:** run `cat truststore_built.pem` and copy the output. In GitHub, open the test trust store file, edit it with the pencil icon, select all and paste. Commit, raise the PR, and merge.
4. **Pipeline run 2** (trust store pipeline).
5. Verify:

   ```bash
   aws s3 cp s3://$TS_BUCKET/$TS_KEY truststore_after.pem
   diff <(fp_list truststore_built.pem) <(fp_list truststore_after.pem) && echo "S3 matches the built file"
   aws cloudfront get-trust-store --identifier "$TS_ID" \
     --query 'TrustStore.{Status:Status,Certs:NumberOfCaCertificates,Modified:LastModifiedTime}'
   ```

   Expect: `S3 matches the built file`; `Status: active`; `Certs` the same as in P5; `Modified` today.

   If `Modified` is not today, the pipeline didn't refresh CloudFront, which doesn't re-read S3 by itself. Refresh it manually:

   ```bash
   ETAG=$(aws cloudfront get-trust-store --identifier "$TS_ID" --query ETag --output text)
   aws cloudfront update-trust-store --id "$TS_ID" --if-match "$ETAG" \
     --ca-certificates-bundle-source "CaCertificatesBundleS3Location={Bucket=$TS_BUCKET,Key=$TS_KEY,Region=<bucket region from P5>}"
   ```

   If the trust store is itself a CloudFormation resource, update it through its stack instead, so it doesn't drift.

**W6. Issue the client cert** (A):

```bash
CERT_ARN=$(aws acm-pca issue-certificate --region $AWS_REGION \
  --certificate-authority-arn "$ISSUING_ARN" --csr fileb://csr.csr \
  --signing-algorithm SHA256WITHRSA \
  --template-arn arn:aws:acm-pca:::template/EndEntityClientAuthCertificate/V1 \
  --validity Value=$CLIENT_DAYS,Type=DAYS --query CertificateArn --output text); echo "$CERT_ARN"
aws acm-pca wait certificate-issued --region $AWS_REGION \
  --certificate-authority-arn "$ISSUING_ARN" --certificate-arn "$CERT_ARN"
aws acm-pca get-certificate --region $AWS_REGION --certificate-authority-arn "$ISSUING_ARN" \
  --certificate-arn "$CERT_ARN" --query Certificate --output text > signed_certificate.pem
aws acm-pca get-certificate --region $AWS_REGION --certificate-authority-arn "$ISSUING_ARN" \
  --certificate-arn "$CERT_ARN" --query CertificateChain --output text > certificate_chain.pem
cat signed_certificate.pem certificate_chain.pem > test_client_full_chain.pem

openssl verify -CAfile root_ca_renewed.pem -untrusted issuing_ca_renewed.pem signed_certificate.pem   # OK
openssl x509 -in signed_certificate.pem -noout -subject -issuer -enddate -serial -ext extendedKeyUsage
```

Expect: issuer *Issuing CA 01*; end date one year out; EKU *TLS Web Client Authentication*.

**W7. Package and send** (A):

```bash
openssl x509 -noout -modulus -in signed_certificate.pem | openssl md5
openssl rsa  -noout -modulus -in test_client.key        | openssl md5        # must match
openssl pkcs12 -export -inkey test_client.key -in signed_certificate.pem \
  -certfile certificate_chain.pem -name "testtescoinsurance-client" -out test_client.p12   # asks for a password
zip test_client.zip test_client.p12
```

Download `/home/cloudshell-user/chg0035999/test_client.zip` and put it in the approved secure share for Tapaswini Beura, Radu, Chris Taggart and Christian Welsh. Send the password by another channel, along with message 8.2.

If an older Windows or Java system can't import the `.p12`, build a compatible one:

```bash
openssl pkcs12 -export -inkey test_client.key -in signed_certificate.pem -certfile certificate_chain.pem \
  -certpbe PBE-SHA1-3DES -keypbe PBE-SHA1-3DES -macalg sha1 \
  -name "testtescoinsurance-client" -out test_client_compat.p12
```

**W8. Test** (A; CloudShell has outbound internet):

```bash
curl -sS -o /dev/null -w 'new cert: %{http_code}\n' --cert test_client_full_chain.pem --key test_client.key "$MTLS_URL"
curl -sS -o /dev/null -w 'no cert:  %{http_code}\n' "$MTLS_URL"
```

Expect: the new cert gets an HTTP status code (handshake accepted). With no cert, the call fails at TLS, if mTLS is required on that distribution.

**W9. Evidence and clean-up**
- Add to CHG0035999:
  - the change set table (W1) and `UPDATE_COMPLETE`;
  - the CA `NotAfter` dates and SHA-256 fingerprints (W3);
  - `CERT_ARN` and serial (W6);
  - the trust store before/after counts and `Modified` (P5, W5);
  - the curl results (W8).
- Once the client confirms receipt, delete the private material in A:
  `shred -u test_client.key test_client.p12 test_client_compat.p12 test_client.zip 2>/dev/null`
  Keep `csr.csr` and the public certificates.

---

## 6. If something goes wrong

| Situation | What to do |
|---|---|
| The change set isn't exactly the 4 rows | Don't execute. Delete the change set and check the template against 2.1. |
| The update fails and rolls back | Run W3: the CAs should be ACTIVE with the old dates. Read the failed event's reason, fix it, and re-run. If time is short, use the **console fallback**: Private CA → Root CA 01 → Actions → **Install CA certificate** → 25 years; then Issuing CA 01 → **Install CA certificate** → AWS Private CA → parent Root CA 01 → 15 years → path length 0. Continue from W3. The stack will then differ from the CAs; re-run the pipeline later to realign it. |
| Rollback itself fails (`UPDATE_ROLLBACK_FAILED`) | Stop. Run W3 to see which certificates the CAs hold (they keep working either way), and escalate to Raju before any retry. |
| A client breaks after the trust store swap | Revert the trust store PR (GitHub **Revert** button) and re-run the trust store pipeline. Or upload `truststore_before.pem` and refresh the trust store (W5 step 5). |
| Renewed CA certificates | No backout needed: old client certs keep working with them. |

---

## 7. After the window

| When | What | Who |
|---|---|---|
| 22 to 24 Dec | ProofID swaps the two CA certs and confirms in writing | Chris |
| 22 to 24 Dec | Testing team installs the new cert, tests against ProofID, switches | Testing team |
| By 24 Dec | Hand over to Nitin (this README, CHG evidence) | Kunal |
| 29 Dec | If ProofID hasn't confirmed, escalate to Raju and Chris | Nitin |
| 31 Dec | Old CA certs expire. Monitor; no impact expected. | Nitin / Kunal |
| January | Add CA and client cert expiry checks to the ops-monitor scan | Kunal |

---

## 8. Messages

### 8.1 To Chris, for ProofID (at W4)

> Subject: CHG0035999: renewed testtescoinsurance.com CA certificates for ProofID
>
> Hi Chris,
>
> The testtescoinsurance.com root and intermediate CA certificates have been renewed under CHG0035999. Attached:
> - `root_ca_renewed.pem`: testtescoinsurance.com Root CA 01 (Test Only), valid to <date>, SHA-256 <fingerprint>
> - `issuing_ca_renewed.pem`: testtescoinsurance.com Issuing CA 01 (Test Only), valid to <date>, SHA-256 <fingerprint>
> - `testtescoinsurance-ca-bundle-renewed.pem`: both in one file
>
> The names and keys are unchanged; only the expiry dates are new. Please ask ProofID to replace the current two certificates in their trust store with these **before 31/12**, and to confirm once done. Existing client certificates keep working with the renewed CAs.
>
> Thanks, Kunal

### 8.2 To the testing team (at W7)

> Subject: New testtescoinsurance.com client certificate: replace before 31/12
>
> Your new certificate is in `test_client.zip` → `test_client.p12` (certificate, private key and chain). The password will come separately. There's no CSR for you to use.
>
> 1. Install it:
>    - **Windows/IIS:** double-click `test_client.p12`, choose Local Machine, then the Personal store, and enter the password. Point your application to the new certificate.
>    - **Java:** use `test_client.p12` as your keystore (type PKCS12) with the password.
>    - **Linux / nginx / curl:**
>      `openssl pkcs12 -in test_client.p12 -nocerts -nodes -out test_client.key`
>      `openssl pkcs12 -in test_client.p12 -nokeys -out test_client_full_chain.pem`
>      `chmod 600 test_client.key`, then point your config at both files.
> 2. Test against ProofID, then switch. You can switch as soon as the test passes.
> 3. Test command: `curl --cert test_client_full_chain.pem --key test_client.key https://<endpoint>`
> 4. Finish before 31/12; the old certificate stops working that day.
> 5. Reply with your test result and remove the old certificate and key.
>
> If the `.p12` won't import on an older system, ask us for a "compatible" version.

---

## 9. AWS documentation used

- Reissuing a CA certificate (and why CAs used by ACM must be reissued): https://docs.aws.amazon.com/privateca/latest/userguide/ca-lifecycle.html
- Installing a CA certificate (console fallback; works on Active root and subordinate CAs): https://docs.aws.amazon.com/privateca/latest/userguide/PCACertInstall.html
- `AWS::ACMPCA::Certificate` (a Validity change replaces the resource): https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-acmpca-certificate.html
- `AWS::ACMPCA::CertificateAuthorityActivation` (a Certificate change updates without interruption): https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-acmpca-certificateauthorityactivation.html
- CloudFront trust stores (the bundle is read once from S3): https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/trust-stores-certificate-management.html
- CloudShell (sudo and zip preinstalled, outbound internet by default): https://docs.aws.amazon.com/cloudshell/latest/userguide/welcome.html
