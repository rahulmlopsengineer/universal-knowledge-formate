import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { FormatExplorerView } from "@/components/conversion-pages";

const valid=new Set(["pdf","ukf","docx","markdown","md","txt","html","json"]);
const ids:Record<string,string>={markdown:"md"};
export async function generateMetadata({params}:{params:Promise<{format:string}>}):Promise<Metadata>{const {format}=await params;if(!valid.has(format))return {title:"Format not found — UKF"};const title=format==="md"||format==="markdown"?"Markdown":format.toUpperCase();const slug=format==="md"?"markdown":format;return {title:`${title} Format Guide — UKF`,description:`Understand ${title}, its strengths and limitations, supported UKF conversion options, and related formats.`,alternates:{canonical:`/formats/${slug}`}}}
export default async function Page({params}:{params:Promise<{format:string}>}){const {format}=await params;if(!valid.has(format))notFound();return <FormatExplorerView format={ids[format]||format}/>}
