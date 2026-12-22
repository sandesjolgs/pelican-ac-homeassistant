ARG BUILD_ARCH=aarch64
FROM ghcr.io/home-assistant/${BUILD_ARCH}-base:latest
RUN apk add --no-cache python3 py3-pip && \
    pip3 install --no-cache-dir --break-system-packages pyserial "paho-mqtt>=2.0"
COPY run.sh pelican.py /
RUN chmod a+x /run.sh
CMD ["/run.sh"]
