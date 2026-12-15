import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { DocumentConverterView } from "@/components/conversion-pages";

const tools:Record<string,{target:string;title:string;description:string}>={
 "pdf-to-word":{target:"docx",title:"PDF to Word Converter — UKF",description:"Reconstruct editable DOCX text and basic headings from PDF with clear layout limitations."},
 "pdf-to-markdown":{target:"md",title:"PDF to Markdown Converter — UKF",description:"Extract PDF text into Markdown with conservative heading and page boundary hints."},
 "pdf-to-text":{target:"txt",title:"PDF to Text Converter — UKF",description:"Extract readable text and page references from text-based PDFs."},
 "pdf-to-html":{target:"html",title:"PDF to HTML Converter — UKF",description:"Create safe semantic HTML from extractable PDF text with clear layout and image limitations."},
 "ukf-to-pdf":{target:"pdf",title:"UKF to PDF Export — UKF",description:"Create a readable reconstructed PDF from package text and source page references."},
 "ukf-to-markdown":{target:"md",title:"UKF to Markdown Export — UKF",description:"Export package chunks and source page notes to Markdown."}
};
export async function generateMetadata({params}:{params:Promise<{tool:string}>}):Promise<Metadata>{const {tool}=await params;return tools[tool]?{title:tools[tool].title,description:tools[tool].description,alternates:{canonical:`/tools/${tool}`}}:{title:"Tool not found — UKF"}}
export default async function Page({params}:{params:Promise<{tool:string}>}){const {tool}=await params;const item=tools[tool];if(!item)notFound();return <DocumentConverterView initialTarget={item.target}/>}
