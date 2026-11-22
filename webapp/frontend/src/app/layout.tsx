import type { Metadata } from "next";
import { Orbitron } from "next/font/google";
import "./globals.css";

const orbitron = Orbitron({
    subsets: ["latin"],
    weight: ["400", "700"],
    display: "swap",
    variable: "--font-orbitron",
});

export const metadata: Metadata = {
    title: "PVDX Mission Control",
    description: "Block-based coding environment for PVDX",
};

export default function RootLayout({
    children,
}: Readonly<{
    children: React.ReactNode;
}>) {
    return (
        <html lang="en" className={orbitron.variable}>
            <body className="font-sans antialiased">{children}</body>
        </html>
    );
}
