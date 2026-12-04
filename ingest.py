import os
import chromadb
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer

DATA_DIR = "knowledge_base"
DB_DIR = "chroma_db"

model = SentenceTransformer("all-MiniLM-L6-v2")

client = chromadb.PersistentClient(path=DB_DIR)

collection = client.get_or_create_collection(
    name="hackathon_knowledge"
)

def read_document(path):
    if path.endswith(".pdf"):
        reader = PdfReader(path)
        return "\n".join(
            page.extract_text() or ""
            for page in reader.pages
        )
    elif path.endswith(".txt"):
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    return ""

def ingest():
    if not os.path.isdir(DATA_DIR):
        raise FileNotFoundError(DATA_DIR)

    ids, documents, metadatas = [], [], []

    for filename in os.listdir(DATA_DIR):
        path = os.path.join(DATA_DIR, filename)

        if not filename.lower().endswith((".pdf", ".txt")):
            continue

        content = read_document(path)
        chunks = [
            content[i:i+800]
            for i in range(0, len(content), 800)
            if content[i:i+800].strip()
        ]

        for index, chunk in enumerate(chunks):
            ids.append(f"{filename}_{index}")
            documents.append(chunk)
            metadatas.append({
                "source": filename,
                "chunk": index
            })

    if not documents:
        raise ValueError("No readable PDF or TXT documents found.")

    embeddings = model.encode(documents).tolist()

    collection.upsert(
        ids=ids,
        documents=documents,
        embeddings=embeddings,
        metadatas=metadatas
    )

    print(f"Successfully indexed {len(documents)} chunks.")

if __name__ == "__main__":
    ingest()
