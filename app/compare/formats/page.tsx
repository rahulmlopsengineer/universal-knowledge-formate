import type { Metadata } from "next";
import { FormatComparisonView } from "@/components/conversion-pages";
export const metadata:Metadata={title:"Technical Format Comparison — UKF",description:"Compare PDF, DOCX, Markdown, text, HTML, JSON and UKF characteristics."};
export default function Page(){return <FormatComparisonView/>}
