import sys
from ukf import UKFReader

package_path = sys.argv[1] if len(sys.argv) > 1 else "research-library.ukf"
query = " ".join(sys.argv[2:]) or "machine learning architecture"
with UKFReader.open(package_path) as package:
    for hit in package.search(query, top_k=5):
        print(f"{hit.document_name} pages {hit.source_pages}: {hit.content}")
