# Pinned base image matching .env.example (no :latest)
FROM tomcat:10.1.30-jdk21-temurin-jammy

ARG OTEL_AGENT_VERSION=2.8.0

# Build ROOT.war cleanly inside the pinned JDK 21 Tomcat image
WORKDIR /build
COPY src/ /build/src/

RUN mkdir -p /build/out/WEB-INF/classes /build/out/WEB-INF/lib /opt/otel \
    && cp /build/src/main/webapp/WEB-INF/web.xml /build/out/WEB-INF/web.xml \
    && javac -encoding UTF-8 \
        -cp "/usr/local/tomcat/lib/servlet-api.jar" \
        -d /build/out/WEB-INF/classes \
        /build/src/main/java/com/deloitte/sre/obs/*.java \
    && rm -rf /usr/local/tomcat/webapps/* \
    && jar -cf /usr/local/tomcat/webapps/ROOT.war -C /build/out . \
    && rm -rf /build

# Download pinned OpenTelemetry Java Agent (non-blocking OTLP trace instrumentation)
RUN curl -fsSL \
    "https://github.com/open-telemetry/opentelemetry-java-instrumentation/releases/download/v${OTEL_AGENT_VERSION}/opentelemetry-javaagent.jar" \
    -o /opt/otel/opentelemetry-javaagent.jar \
    && chmod 0644 /opt/otel/opentelemetry-javaagent.jar

COPY conf/server.xml /usr/local/tomcat/conf/server.xml
COPY conf/setenv.sh /usr/local/tomcat/bin/setenv.sh

# Normalize line endings in case host checkout uses Windows CRLF
RUN sed -i 's/\r$//' /usr/local/tomcat/bin/setenv.sh /usr/local/tomcat/conf/server.xml \
    && chmod +x /usr/local/tomcat/bin/setenv.sh

EXPOSE 8080

HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8080/health >/dev/null || exit 1
