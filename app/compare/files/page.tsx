import type { Metadata } from "next";
import { ActualFileComparisonView } from "@/components/conversion-pages";
export const metadata:Metadata={title:"Compare Actual Files — UKF",description:"Compare extracted text, paragraph changes, structure and metadata for two local documents."};
export default function Page(){return <ActualFileComparisonView/>}
