---
name: add-kafka-consumer
triggers: ["consume a topic", "new Kafka consumer", "listen to events"]
summary: Subscribe a service to a Kafka topic with configuration, handler and replay safety.
---

# Add a Kafka consumer

## Steps

1. Put the topic name in configuration (`.env.example` or `config/app.yml`), never in code.
2. Write a handler that reads only the fields it needs from the payload and ignores the rest.
3. Register the handler next to the other subscriptions.
4. Make the handler idempotent: events can be delivered twice.
5. Add a test that feeds a recorded payload to the handler.
