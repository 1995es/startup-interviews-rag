"use client";

import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport } from "ai";
import { ArrowUp, Square } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { AssistantMessage, messageSources, SearchingLine, UserMessage } from "@/components/message";
import { SelectionShare } from "@/components/selection-share";
import { Button } from "@/components/ui/button";
import { Drawer, DrawerContent, DrawerTitle } from "@/components/ui/drawer";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { VideoPanel } from "@/components/video-panel";
import { useMediaQuery } from "@/hooks/use-media-query";
import { chatRequestBody } from "@/lib/chat-request";
import type { Source } from "@/lib/citations";
import { exampleQuestions, t } from "@/lib/strings";

const MAX_QUESTION_CHARS = 500;

const transport = new DefaultChatTransport({
  api: "/api/chat",
  prepareSendMessagesRequest: ({ id, messages }) => ({ body: chatRequestBody(id, messages) }),
});

export function Chat() {
  const { messages, sendMessage, status, error, regenerate, stop, setMessages, clearError } =
    useChat({ transport });
  const [video, setVideo] = useState<Source | null>(null);
  const desktop = useMediaQuery("(min-width: 768px)");
  const busy = status === "submitted" || status === "streaming";

  const ask = (text: string) => {
    const question = text.trim();
    if (!question || busy) return;
    clearError();
    sendMessage({ text: question });
  };

  const reset = () => {
    stop();
    setMessages([]);
    clearError();
    setVideo(null);
  };

  const sourcesOf = useCallback(
    (answer: Element) => {
      const id = answer.closest("[data-message-id]")?.getAttribute("data-message-id");
      const message = messages.find((m) => m.id === id);
      return message ? messageSources(message) : [];
    },
    [messages],
  );

  const conversation = (
    <div className="flex h-full flex-col">
      {messages.length === 0 ? (
        <Welcome onAsk={ask} />
      ) : (
        <Messages
          messages={messages}
          status={status}
          error={error}
          onRetry={() => regenerate()}
          onOpen={setVideo}
          onReset={reset}
        />
      )}
      {messages.length > 0 && (
        <div className="mx-auto w-full max-w-2xl px-4 pb-4">
          <QuestionInput onAsk={ask} busy={busy} onStop={stop} />
        </div>
      )}
      <Footer />
    </div>
  );

  return (
    <>
      <ResizablePanelGroup orientation="horizontal" className="h-dvh">
        <ResizablePanel id="chat" minSize="30%">
          {conversation}
        </ResizablePanel>
        {desktop && video && (
          <>
            <ResizableHandle />
            <ResizablePanel id="video" defaultSize="40%" minSize="25%" maxSize="60%">
              <VideoPanel source={video} onClose={() => setVideo(null)} />
            </ResizablePanel>
          </>
        )}
      </ResizablePanelGroup>
      {!desktop && (
        <Drawer open={video !== null} onOpenChange={(open) => !open && setVideo(null)}>
          <DrawerContent>
            <DrawerTitle className="sr-only">{video?.title}</DrawerTitle>
            {video && <VideoPanel source={video} />}
          </DrawerContent>
        </Drawer>
      )}
      <SelectionShare sourcesOf={sourcesOf} />
    </>
  );
}

function Welcome({ onAsk }: { onAsk: (text: string) => void }) {
  return (
    <main className="flex flex-1 flex-col items-center justify-center px-4">
      <div className="w-full max-w-2xl">
        <h1 className="text-2xl font-semibold tracking-tight">{t.name}</h1>
        <p className="mt-2 text-muted-foreground">{t.tagline}</p>
        <div className="mt-8">
          <QuestionInput onAsk={onAsk} busy={false} autoFocus />
        </div>
        <ul className="mt-4 flex flex-col items-start gap-1">
          {exampleQuestions.map((question) => (
            <li key={question}>
              <button
                type="button"
                onClick={() => onAsk(question)}
                className="rounded-md px-2 py-1 text-left text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                {question}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </main>
  );
}

function Messages({
  messages,
  status,
  error,
  onRetry,
  onOpen,
  onReset,
}: {
  messages: ReturnType<typeof useChat>["messages"];
  status: ReturnType<typeof useChat>["status"];
  error: Error | undefined;
  onRetry: () => void;
  onOpen: (source: Source) => void;
  onReset: () => void;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const last = messages.at(-1);

  useEffect(() => {
    const element = scroller.current;
    if (element && atBottom.current) element.scrollTop = element.scrollHeight;
  }, [messages, status]);

  return (
    <div
      ref={scroller}
      onScroll={(e) => {
        const el = e.currentTarget;
        atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
      }}
      className="flex-1 overflow-y-auto"
    >
      <header className="sticky top-0 z-10 bg-background/90 backdrop-blur">
        <div className="mx-auto flex max-w-2xl items-center justify-between px-4 py-3">
          <button type="button" onClick={onReset} className="text-sm font-semibold tracking-tight">
            {t.name}
          </button>
          <Button variant="ghost" size="sm" onClick={onReset}>
            {t.newChat}
          </Button>
        </div>
      </header>
      <div className="mx-auto flex max-w-2xl flex-col gap-8 px-4 pt-4 pb-8">
        {messages.map((message) => (
          <div key={message.id} data-message-id={message.id}>
            {message.role === "user" ? (
              <UserMessage message={message} />
            ) : (
              <AssistantMessage
                message={message}
                streaming={status === "streaming" && message === last}
                onOpen={onOpen}
              />
            )}
          </div>
        ))}
        {status === "submitted" && <SearchingLine />}
        {error && (
          <div className="flex items-center gap-3 text-sm" role="alert">
            <p className="text-muted-foreground">{errorText(error)}</p>
            <Button variant="outline" size="sm" onClick={onRetry}>
              {t.retry}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

/** The API sends a short Spanish sentence; anything else gets a generic one. */
function errorText(error: Error): string {
  const message = error.message?.trim() ?? "";
  return message && message.length < 200 && !message.startsWith("{") && !message.startsWith("<")
    ? message
    : t.genericError;
}

function QuestionInput({
  onAsk,
  busy,
  onStop,
  autoFocus,
}: {
  onAsk: (text: string) => void;
  busy: boolean;
  onStop?: () => void;
  autoFocus?: boolean;
}) {
  const [text, setText] = useState("");

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (!text.trim() || busy) return;
    onAsk(text);
    setText("");
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
  };

  return (
    <form
      onSubmit={submit}
      className="flex items-end gap-2 rounded-2xl border bg-background p-2 shadow-xs focus-within:border-ring"
    >
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder={t.placeholder}
        maxLength={MAX_QUESTION_CHARS}
        rows={1}
        autoFocus={autoFocus}
        aria-label={t.placeholder}
        className="field-sizing-content max-h-40 min-h-9 flex-1 resize-none bg-transparent px-2 py-1.5 outline-none placeholder:text-muted-foreground"
      />
      {busy && onStop ? (
        <Button type="button" size="icon" variant="secondary" onClick={onStop} aria-label={t.stop}>
          <Square className="fill-current" />
        </Button>
      ) : (
        <Button type="submit" size="icon" disabled={!text.trim() || busy} aria-label={t.send}>
          <ArrowUp />
        </Button>
      )}
    </form>
  );
}

function Footer() {
  return (
    <footer className="px-4 pb-3 text-center text-xs text-muted-foreground">
      {t.independent}{" "}
      <Link href="/acerca" className="underline-offset-4 hover:text-foreground hover:underline">
        {t.about}
      </Link>
    </footer>
  );
}
