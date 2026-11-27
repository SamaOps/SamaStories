"""Private object storage. Nothing is public; files are served through the authenticated API."""
from .config import get_settings

_client = None


def client():
    global _client
    if _client is None:
        import boto3
        from botocore.config import Config
        s = get_settings()
        _client = boto3.client("s3", endpoint_url=s.s3_endpoint, region_name=s.s3_region,
                               aws_access_key_id=s.s3_access_key, aws_secret_access_key=s.s3_secret_key,
                               config=Config(signature_version="s3v4", retries={"max_attempts": 3}))
    return _client


def ensure_bucket() -> None:
    from botocore.exceptions import ClientError
    s = get_settings()
    try:
        client().head_bucket(Bucket=s.s3_bucket)
    except ClientError:
        client().create_bucket(Bucket=s.s3_bucket)


def put(key: str, data: bytes, content_type: str) -> None:
    s = get_settings()
    extra = {"ServerSideEncryption": s.s3_sse} if s.s3_sse else {}
    client().put_object(Bucket=s.s3_bucket, Key=key, Body=data, ContentType=content_type, **extra)


def get(key: str) -> bytes:
    return client().get_object(Bucket=get_settings().s3_bucket, Key=key)["Body"].read()


def delete(key: str) -> None:
    client().delete_object(Bucket=get_settings().s3_bucket, Key=key)


def delete_prefix(prefix: str) -> None:
    s = get_settings()
    pages = client().get_paginator("list_objects_v2").paginate(Bucket=s.s3_bucket, Prefix=prefix)
    for page in pages:
        objs = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if objs:
            client().delete_objects(Bucket=s.s3_bucket, Delete={"Objects": objs})


class MemoryStorage:
    """Drop-in replacement used by tests."""
    def __init__(self):
        self.files: dict[str, tuple[bytes, str]] = {}

    def install(self):
        import sys
        mod = sys.modules[__name__]
        mod.put = lambda k, d, ct: self.files.__setitem__(k, (d, ct))
        mod.get = lambda k: self.files[k][0]
        mod.delete = lambda k: self.files.pop(k, None)
        mod.delete_prefix = lambda p: [self.files.pop(k) for k in list(self.files) if k.startswith(p)]
        mod.ensure_bucket = lambda: None
        mod.memory = self
        return self


class LocalStorage:
    """Files in a local folder. Development only."""
    def __init__(self, root: str):
        import os
        self.root = os.path.abspath(root)
        os.makedirs(self.root, exist_ok=True)

    def _p(self, key: str) -> str:
        import os
        path = os.path.abspath(os.path.join(self.root, key))
        if not path.startswith(self.root + os.sep):
            raise ValueError("bad key")
        return path

    def install(self):
        import os
        import shutil
        import sys
        mod = sys.modules[__name__]

        def _put(k, d, ct):
            os.makedirs(os.path.dirname(self._p(k)), exist_ok=True)
            open(self._p(k), "wb").write(d)
        mod.put = _put
        mod.get = lambda k: open(self._p(k), "rb").read()
        mod.delete = lambda k: os.path.exists(self._p(k)) and os.remove(self._p(k))
        mod.delete_prefix = lambda pre: shutil.rmtree(self._p(pre), ignore_errors=True)
        mod.ensure_bucket = lambda: None
        return self


if get_settings().storage_backend == "local":
    LocalStorage(get_settings().local_storage_dir).install()
