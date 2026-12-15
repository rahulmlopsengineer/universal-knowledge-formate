"""Example adapter boundary: UKF retrieves sources; the host app decides next steps."""

import json
import sys
from ukf import UKFReader

package_path, query = sys.argv[1], " ".join(sys.argv[2:])
with UKFReader.open(package_path) as package:
    context = [{"text": hit.content, "document": hit.document_name,
                "document_id": hit.document_id, "chunk_id": hit.chunk_id,
                "source_pages": list(hit.source_pages)}
               for hit in package.search(query, top_k=5)]
print(json.dumps({"query": query, "retrieved_context": context}, ensure_ascii=False, indent=2))
