import { SearchBar } from "@/components/search/search-bar";
import { ResultsTable } from "@/components/search/results-table";

export default function SearchPage() {
  return (
    <div className="space-y-6">
      <SearchBar />
      <ResultsTable />
    </div>
  );
}
