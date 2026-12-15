import Link from "next/link";
import type { Metadata } from "next";
import { FormatExplorerView } from "@/components/conversion-pages";
import { AdSlot } from "@/components/layout";
export const metadata:Metadata={title:"Document Format Explorer — UKF",description:"Learn what PDF, DOCX, Markdown, TXT, HTML, JSON and UKF are designed to do."};
export default function Page(){return <><FormatExplorerView/><div className="shell"><AdSlot placement="educational-content"/></div><section className="shell panel format-index"><h2>Explore a format</h2><div className="related-links">{[["PDF","pdf"],["UKF","ukf"],["DOCX","docx"],["Markdown","markdown"],["TXT","txt"],["HTML","html"]].map(([name,id])=><Link key={id} href={`/formats/${id}`}>{name} format →</Link>)}</div></section></>}
