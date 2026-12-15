import type { Metadata } from "next";
import { DocumentConverterView } from "@/components/conversion-pages";
export const metadata:Metadata={title:"Document Converter — UKF",description:"Convert supported PDF, DOCX, Markdown, text, HTML and UKF files locally with clear output warnings."};
export default function Page(){return <DocumentConverterView/>}
