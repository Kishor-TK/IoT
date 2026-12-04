import chromadb
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("all-MiniLM-L6-v2")

client = chromadb.PersistentClient(path="chroma_db")

collection = client.get_or_create_collection(
    name="hackathon_knowledge"
)

def search_knowledge(question, top_k=3):
    if collection.count() == 0:
        raise ValueError("Knowledge base is empty. Run ingest.py first.")

    embedding = model.encode([question]).tolist()

    results = collection.query(
        query_embeddings=embedding,
        n_results=min(top_k, collection.count())
    )

    matches = []

    for document, metadata, distance in zip(
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0]
    ):
        matches.append({
            "content": document,
            "source": metadata["source"],
            "distance": distance
        })

    return matches

if __name__ == "__main__":
    question = input("Enter your question: ")

    matches = search_knowledge(question)

    for item in matches:
        print("\nSource:", item["source"])
        print("Content:", item["content"])
        print("Distance:", item["distance"])
