import type { Metadata } from "next";
import Link from "next/link";
import { t } from "@/lib/strings";

export const metadata: Metadata = { title: `${t.about} · ${t.name}` };

export default function AboutPage() {
  return (
    <main className="mx-auto max-w-2xl px-4 py-12 leading-7">
      <Link href="/" className="text-sm text-muted-foreground hover:text-foreground">
        ← {t.back}
      </Link>
      <h1 className="mt-6 text-2xl font-semibold tracking-tight">{t.about}</h1>
      <div className="mt-6 space-y-4">
        {t.aboutParagraphs.map((paragraph) => (
          <p key={paragraph}>{paragraph}</p>
        ))}
        <p>
          {t.openSource}{" "}
          <a
            href="https://github.com/1995es/startup-interviews-rag"
            className="text-brand underline-offset-4 hover:underline"
          >
            startup-interviews-rag
          </a>
          .
        </p>
      </div>
    </main>
  );
}
