import type { Metadata } from "next";
import Link from "next/link";

const guides=[
 ["document-format-for-ai-retrieval","Choosing a document format for AI knowledge retrieval","PDF, DOCX, Markdown, JSON and UKF trade-offs for structured, cited retrieval."],
 ["how-document-chunking-works","How document chunking works","Chunk size, overlap, sections, page references and UKF's actual defaults."],
 ["keyword-vs-semantic-search","Keyword search vs semantic search","When exact terms, vectors or hybrid retrieval fit a local search workflow."],
 ["reduce-repeated-document-processing","Reduce repeated document processing","Use checksums and reproducible settings while understanding current engine limits."],
 ["create-a-searchable-document-library","Create a searchable document library","Prepare sources, inspect OCR, choose indexes and validate citations."],
];
export const metadata:Metadata={title:"Document and Knowledge Guides — UKF",description:"Practical guides to document formats, chunking, retrieval, and searchable local knowledge libraries."};
export default function Page(){return <main className="shell page"><div className="page-title"><div className="eyebrow">Documentation and learning</div><h1 className="display">Practical guides for document workflows</h1><p>Technical explanations that reflect the UKF engine's current formats, limits and local processing behavior.</p></div><div className="grid grid-3">{guides.map(([slug,title,description])=><Link className="card" href={`/learn/${slug}`} key={slug}><h2>{title}</h2><p>{description}</p><span className="compare-after">Read guide →</span></Link>)}</div><section className="section"><div className="section-heading"><h2 className="display">Try the tools</h2></div><div className="related-links"><Link href="/document-converter">Document converter</Link><Link href="/compare/formats">Format comparison</Link><Link href="/compare/files">Actual file comparison</Link><Link href="/tools/pdf-to-html">PDF to HTML converter</Link></div></section></main>}
