```mermaid
flowchart TD
    subgraph External["External"]
        Portal[("Investor Portal")]
        Claude[("Anthropic Claude API")]
        User(["User"])
    end

    subgraph Frontend["Frontend (Web UI)"]
        Dashboard["Document Dashboard"]
        ChatUI["Grounded Chat Panel"]
    end

    subgraph Backend["FastAPI Backend"]
        API["REST API"]
        Crawler["Crawler (Playwright)"]
        Extractor["Text Extractor (pypdf)"]
        Classifier["Document Classifier"]
        Retriever["Retriever (RAG)"]
        ChatService["Grounded Chat Service"]
    end

    subgraph Storage["Storage"]
        DB[("SQLite: documents, classifications, chat history")]
        Files[("Downloads dir: raw files")]
    end

    User --> Dashboard
    User --> ChatUI
    Dashboard --> API
    ChatUI --> API

    API --> Crawler
    API --> Classifier
    API --> ChatService

    Crawler -->|login + navigate| Portal
    Crawler -->|download| Files
    Crawler -->|record metadata| DB

    Extractor --> Files
    Extractor --> DB

    Classifier --> Extractor
    Classifier -->|classify + confidence| Claude
    Classifier -->|flag low confidence| DB

    ChatService --> Retriever
    Retriever --> DB
    ChatService -->|grounded answer + citations| Claude
    ChatService --> ChatUI
```
