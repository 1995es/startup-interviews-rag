// The project name: "Interviews with founders".
const name = "Entrevistas a fundadores";

/**
 * All the text of the interface, in Spanish (the users and the content are
 * Spanish). The comments give the English meaning.
 */
export const t = {
  // The project name and one line on what it does.
  name,
  tagline:
    "Pregunta y responden los fundadores del podcast de Itnig, con el minuto exacto del vídeo.",
  // The input.
  placeholder: "Pregunta algo sobre cómo crear una startup",
  send: "Enviar",
  stop: "Detener",
  newChat: "Nueva conversación",
  // While the API searches: "Searching the interviews..."
  searching: "Buscando en las entrevistas…",
  // "8 sources" / "1 source".
  sources: (n: number) => (n === 1 ? "1 fuente" : `${n} fuentes`),
  // Citation button: "Source 2: Octavi Uyà, minute 8:16".
  citationLabel: (n: number, who: string | null, time: string) =>
    `Fuente ${n}${who ? `: ${who}` : ""}, minuto ${time}`,
  // The error states.
  retry: "Reintentar",
  genericError: "Algo ha fallado. Inténtalo de nuevo.",
  // The video panel.
  closePanel: "Cerrar vídeo",
  openOnYouTube: "Ver en YouTube",
  embedBlocked: "Este vídeo no se puede ver aquí.",
  minute: (time: string) => `Minuto ${time}`,
  // Share.
  shareX: "Compartir en X",
  shareLinkedIn: "Compartir en LinkedIn",
  shareNative: "Compartir",
  copy: "Copiar",
  copied: "Copiado",
  // Footer and about page.
  independent: "Proyecto independiente, sin relación con Itnig.",
  about: "Acerca de",
  back: "Volver",
  // The paragraphs of the about page, in order:
  // 1. The project is independent. It has no relation to Itnig or to the people
  //    in the interviews.
  // 2. The answers come from the public interviews of the Itnig podcast on
  //    YouTube. A language model finds the parts about the question and writes a
  //    summary with the sources. Each number goes to the minute of the video.
  // 3. A language model writes the summary, not the people in the interviews. It
  //    can have errors: check the important points in the video.
  // 4. The questions go to a provider of language models. The server logs them
  //    without the IP address. The conversation stays only in the browser and
  //    goes away when the page loads again.
  aboutParagraphs: [
    `${name} es un proyecto independiente. No tiene relación con Itnig ni con las personas entrevistadas.`,
    "Las respuestas salen de las entrevistas públicas del podcast de Itnig en YouTube. Un modelo de lenguaje busca los fragmentos que tratan tu pregunta y escribe un resumen con las fuentes. Cada número del texto lleva al minuto del vídeo donde se habla de ello.",
    "El resumen lo escribe un modelo de lenguaje, no las personas entrevistadas. Puede contener errores: comprueba lo importante en el vídeo.",
    "Tus preguntas se envían a un proveedor de modelos de lenguaje para generar la respuesta. El servidor las registra sin tu dirección IP. La conversación solo se guarda en tu navegador y desaparece al recargar la página.",
  ],
  // "The code is open:", then the link to the repository.
  openSource: "El código es abierto:",
} as const;

/**
 * Example questions on the first screen. Each one gives a hit at rank 1 in the
 * retrieval evaluation (docs/answering.md).
 */
export const exampleQuestions = [
  "¿Cómo elijo a qué países expandir mi startup?",
  "¿Qué pasa si Booking o Airbnb entran en mi mercado?",
  "¿Cómo hago que los clientes repitan si solo compran una vez al año?",
  "¿Por qué el SEO es tan importante en un marketplace?",
];
