import ClientAppRouter from "../../src/ClientAppRouter";
import { routeMetadata } from "../../src/utils/routeMetadata";

const routes = [
  "",
  "research",
  "policy-analysis",
  "income-shift",
  "references",
  "budget-lab",
  "changelog",
];

// policyengine.org serves /uk/ai-inequality/<route> from these pages with
// ?country=uk. For a route whose tags name US figures, vercel.json sends that
// request to a copy under uk/ (a route, which runs before the filesystem),
// and that copy keeps the layout's tags.
const ukCopies = ["policy-analysis"];

export function generateStaticParams() {
  return [
    ...routes.map((route) => ({ slug: route ? [route] : [] })),
    ...ukCopies.map((route) => ({ slug: ["uk", route] })),
  ];
}

// Link-preview tags, built at export time. Reading searchParams here would
// stop the static export, so the tags can't follow ?country=.
export async function generateMetadata({ params }) {
  const { slug } = await params;
  return routeMetadata(slug?.join("/") ?? "");
}

export default function Page() {
  return <ClientAppRouter />;
}
