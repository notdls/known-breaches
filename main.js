let db;
const dateFields = Object.freeze({
    breach: 'breach_date',
    index: 'index_date',
    publication: 'published_mo_yr'
});

async function initDB() {
    // Initialize SQL.js
    const SQL = await initSqlJs({
        locateFile: file => `https://sql.js.org/dist/${file}`
    });
    
    db = new SQL.Database();
    
    // Create table structure
    db.run(`CREATE TABLE IF NOT EXISTS breaches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        record_count INTEGER,
        dump_name TEXT,
        breach_date TEXT,
        index_date TEXT,
        published_mo_yr TEXT,
        info TEXT,
        source TEXT
    );
    CREATE TABLE breach_dates (
        breach_id INTEGER NOT NULL,
        kind TEXT NOT NULL,
        start TEXT NOT NULL,
        end TEXT NOT NULL,
        label TEXT NOT NULL,
        PRIMARY KEY (breach_id, kind, start, end, label)
    ) WITHOUT ROWID`);
    
    // Load data
    await getDatasets();
}

function dateLabel({ start, end, precision }) {
    if (precision === 'year') return start.slice(0, 4);
    if (precision === 'month') return start.slice(0, 7);
    if (precision === 'range') return `${start.slice(0, 4)}–${end.slice(0, 4)}`;
    return start;
}

function dateBound(value, upper) {
    value = value.trim();
    if (!value) return null;
    const parts = /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$/.exec(value);
    if (!parts || Number(parts[1]) === 0) throw new Error('Enter dates as YYYY, YYYY-MM or YYYY-MM-DD.');
    const year = Number(parts[1]);
    const month = parts[2] ? Number(parts[2]) : upper ? 12 : 1;
    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
    const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    const day = parts[3] ? Number(parts[3]) : upper ? days[month - 1] : 1;
    if (month < 1 || month > 12 || day < 1 || day > days[month - 1]) {
        throw new Error('Enter a valid calendar date.');
    }
    return `${parts[1]}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
}

async function getDatasets() {
    try {
        const response = await fetch("datasets/combined.json");
        if (!response.ok) throw new Error(`Dataset request returned HTTP ${response.status}`);
        const data = await response.json();
        
        // Begin transaction for bulk insert
        db.run("BEGIN TRANSACTION");
        
        const stmt = db.prepare(`
            INSERT INTO breaches (id, record_count, dump_name, breach_date, index_date, published_mo_yr, info, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        `);
        const insertDate = db.prepare('INSERT INTO breach_dates VALUES (?, ?, ?, ?, ?)');

        data.forEach((item, index) => {
            // Sanitize and provide default values for all fields
            const record_count = parseInt(item.record_count) || 0;
            const dump_name = item.dump_name || 'Unknown';
            const info = item.info || 'N/A';
            const source = item.source || 'Unknown';
            
            stmt.run([
                index + 1,
                record_count,
                dump_name,
                item.breach_date || null,
                item.index_date || null,
                item.published_mo_yr || null,
                info,
                source
            ]);
            for (const kind of Object.keys(dateFields)) {
                for (const range of item.dates?.[kind] || []) {
                    insertDate.run([index + 1, kind, range.start, range.end, dateLabel(range)]);
                }
            }
        });
        
        stmt.free();
        insertDate.free();
        db.run("COMMIT");
        
        // Initial table display
        updateTable();
        
        // Initialize DataTables with server-side processing
        const table = initializeDataTable();
        document.getElementById('date-filters').hidden = false;
        $('#date-kind, #date-from, #date-to').on('change', () => table.draw());
        $('#date-filters').on('submit', event => {
            event.preventDefault();
            table.draw();
        });
        
    } catch (error) {
        console.error('Error loading data:', error);
        // Show error message to user
        const tableDiv = document.getElementById('breach_div');
        const alert = document.createElement('div');
        alert.className = 'alert alert-danger';
        alert.textContent = `Error loading data: ${error.message}`;
        tableDiv.replaceChildren(alert);
    }
}

function initializeDataTable() {
    const recordsTotal = db.exec('SELECT COUNT(*) FROM breaches')[0].values[0][0];
    return $('#breach_table').DataTable({
        serverSide: true,
        processing: true,
        pageLength: 25,
        order: [[0, 'desc']], // Default sort by record count descending
        ajax: function(data, callback) {
            const kind = document.getElementById('date-kind').value;
            const rawField = Object.hasOwn(dateFields, kind) ? dateFields[kind] : dateFields.breach;
            const status = document.getElementById('date-filter-status');
            let from, to;
            try {
                from = dateBound(document.getElementById('date-from').value, false);
                to = dateBound(document.getElementById('date-to').value, true);
                if (from && to && from > to) throw new Error('From must be on or before To.');
                status.textContent = '';
            } catch (error) {
                status.textContent = error.message;
                callback({ draw: data.draw, recordsTotal, recordsFiltered: 0, data: [] });
                return;
            }
            const dateOrder = `(SELECT MIN(start) FROM breach_dates
                WHERE breach_id = breaches.id AND kind = $kind)`;
            const sortColumn = data.order.map(order => {
                const direction = order.dir === 'desc' ? 'DESC' : 'ASC';
                if (order.column === 2) return `${dateOrder} IS NULL, ${dateOrder} ${direction}`;
                const columnName = [
                    'record_count', 'dump_name', null, 'info', 'source'
                ][order.column];
                return columnName ? `${columnName} ${direction}` : null;
            }).filter(Boolean);
            sortColumn.push('breaches.id');

            const conditions = [];
            const params = {};
            if (data.search.value) {
                conditions.push('(dump_name LIKE $search OR info LIKE $search OR source LIKE $search)');
                params.$search = `%${data.search.value}%`;
            }
            if (from || to) {
                let overlap = 'breach_id = breaches.id AND kind = $kind';
                params.$kind = kind;
                if (from) {
                    overlap += ' AND end >= $from';
                    params.$from = from;
                }
                if (to) {
                    overlap += ' AND start <= $to';
                    params.$to = to;
                }
                conditions.push(`EXISTS (SELECT 1 FROM breach_dates WHERE ${overlap})`);
            }
            const whereClause = conditions.length ? `WHERE ${conditions.join(' AND ')}` : '';
            const recordsFiltered = conditions.length ? db.exec(
                `SELECT COUNT(*) FROM breaches ${whereClause}`, params
            )[0].values[0][0] : recordsTotal;
            
            // Get paginated and sorted data
            const result = db.exec(`
                SELECT record_count, dump_name,
                    COALESCE((SELECT GROUP_CONCAT(label, ', ') FROM breach_dates
                              WHERE breach_id = breaches.id AND kind = $kind),
                             ${rawField}, 'N/A'),
                    info, source
                FROM breaches 
                ${whereClause}
                ORDER BY ${sortColumn.join(', ')}
                LIMIT $limit OFFSET $offset`,
                { ...params, $kind: kind, $limit: data.length, $offset: data.start }
            )[0];
            
            const formattedData = (result?.values || []).map(row => {
                return [
                    new Intl.NumberFormat().format(row[0]),
                    row[1],
                    row[2],
                    row[3],
                    row[4]
                ];
            });
            
            callback({
                draw: data.draw,
                recordsTotal,
                recordsFiltered,
                data: formattedData
            });
        },
        columns: [
            { 
                data: 0,
                type: 'num',  // Ensures proper numeric sorting
                render: function(data) {
                    return data;  // Already formatted in formattedData
                }
            },
            { data: 1, render: $.fn.dataTable.render.text() },
            { data: 2, render: $.fn.dataTable.render.text() },
            { data: 3, render: $.fn.dataTable.render.text() },
            { data: 4, render: $.fn.dataTable.render.text() }
        ]
    });
}

function updateTable() {
    const tableDiv = document.getElementById('breach_div');
    tableDiv.innerHTML = `
        <table id="breach_table" class="table table-bordered table-hover table-striped">
            <thead>
                <tr>
                    <th scope="col">Record Count</th>
                    <th scope="col">Name</th>
                    <th scope="col">Date</th>
                    <th scope="col">Info</th>
                    <th scope="col">Source</th>
                </tr>
            </thead>
            <tbody></tbody>
        </table>
    `;
}
