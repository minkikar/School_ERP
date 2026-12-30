#!/bin/sh
# Writes the S3 credentials from the environment, then starts a single-node SeaweedFS.
set -eu
umask 077
cat > /tmp/s3.json <<EOF
{"identities":[{"name":"satrika","credentials":[{"accessKey":"$S3_ACCESS_KEY","secretKey":"$S3_SECRET_KEY"}],"actions":["Admin","Read","Write","List","Tagging"]}]}
EOF
exec weed server -dir=/data -ip=storage -ip.bind=0.0.0.0 \
  -master.volumeSizeLimitMB=128 -volume.max=30 \
  -filer -s3 -s3.port=8333 -s3.config=/tmp/s3.json
