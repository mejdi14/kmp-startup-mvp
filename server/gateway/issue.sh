#!/bin/bash
# Issue on the server only. Never transfer either private key.
set -euo pipefail
umask 077
cd "$HOME/shadow-gateway"
[[ $(stat -c '%u:%a' .) == "$(id -u):700" ]]
ip=192.168.1.212

case ${1:-} in
    init)
        # Refuse to overwrite an existing authority, even after a partial run.
        mkdir authority
        openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
            -noenc -sha256 -days 3650 -subj '/CN=Shadow Mobile LAN Root' \
            -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' \
            -addext 'keyUsage=critical,keyCertSign,cRLSign' \
            -addext 'subjectKeyIdentifier=hash' \
            -keyout authority/ca.key -out authority/ca.pem
        openssl x509 -in authority/ca.pem -outform DER -out shadow-mobile-ca.der
        ;;
    renew) ;;
    *) echo "Usage: bash issue.sh init|renew" >&2; exit 2 ;;
esac

openssl x509 -in authority/ca.pem -checkend $((180 * 86400)) -noout
openssl x509 -in authority/ca.pem -outform DER | cmp - shadow-mobile-ca.der
mkdir -p leaves
leaf=$(mktemp -d "leaves/$(date -u +%Y%m%d)-XXXXXXXX")
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
    -noenc -sha256 -subj "/CN=$ip" -keyout "$leaf/server.key" \
    -out "$leaf/server.csr"
openssl x509 -req -in "$leaf/server.csr" -CA authority/ca.pem \
    -CAkey authority/ca.key -set_serial "0x$(openssl rand -hex 16)" \
    -days 180 -sha256 -out "$leaf/server.pem" -extfile /dev/stdin <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=IP:$ip
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
EXT
openssl verify -purpose sslserver -verify_ip "$ip" -CAfile authority/ca.pem "$leaf/server.pem"
openssl x509 -in "$leaf/server.pem" -noout -dates -ext subjectAltName
chmod 750 "$leaf"
chmod 440 "$leaf/server.key" "$leaf/server.pem"
sha256sum shadow-mobile-ca.der
echo "LEAF=${leaf##*/}"
