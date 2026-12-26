ARG BUILD_FROM=mrdeer1997/miair-next:0.11.2
FROM ${BUILD_FROM}

COPY patch_device_server.py /tmp/patch_device_server.py
RUN python3 /tmp/patch_device_server.py && rm /tmp/patch_device_server.py
