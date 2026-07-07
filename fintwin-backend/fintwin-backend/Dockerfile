FROM maven:3.9.11-eclipse-temurin-17 AS build
WORKDIR /app
COPY pom.xml .
COPY src ./src
RUN mvn -q -DskipTests package

FROM eclipse-temurin:17-jre
WORKDIR /app
COPY --from=build /app/target/fintwin-backend-1.0.0.jar app.jar
EXPOSE ${PORT:-8080}
ENTRYPOINT ["sh", "-c", "java -jar app.jar"]
