import React from 'react';

interface DataTableDetailsProps {
  caption: string;
  columns: string[];
  rows: Array<Array<string | number>>;
}

/** Collapsible text alternative for an SVG chart ("View data as table"). */
export const DataTableDetails: React.FC<DataTableDetailsProps> = ({ caption, columns, rows }) => (
  <details className="mt-3 text-xs">
    <summary className="cursor-pointer font-medium text-accent hover:underline w-fit rounded">
      View data as table
    </summary>
    <div className="mt-2 max-h-64 overflow-auto rounded-lg border border-line">
      <table className="w-full text-left num">
        <caption className="sr-only">{caption}</caption>
        <thead className="bg-raised text-muted sticky top-0">
          <tr>
            {columns.map((col) => (
              <th key={col} scope="col" className="px-3 py-1.5 font-semibold">
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rIdx) => (
            <tr key={rIdx} className="border-t border-line">
              {row.map((cell, cIdx) =>
                cIdx === 0 ? (
                  <th key={cIdx} scope="row" className="px-3 py-1 font-medium">
                    {cell}
                  </th>
                ) : (
                  <td key={cIdx} className="px-3 py-1">
                    {cell}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </details>
);
