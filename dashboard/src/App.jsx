import ProductTable from "./components/ProductTable.jsx";
import TrendsPanel from "./components/TrendsPanel.jsx";

// The store owner's dashboard: a separate site from the store and the
// shopper page. Owner login arrives in S3-03.
export default function App() {
  return (
    <>
      <header className="header">
        <div className="header-inner">
          <span className="logo">Motive</span>
          <span className="muted">Store dashboard</span>
        </div>
      </header>
      <main className="main">
        <ProductTable />
        <TrendsPanel />
      </main>
    </>
  );
}
