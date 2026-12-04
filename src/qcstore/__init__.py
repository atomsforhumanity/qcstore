"""A store for quantum chemistry results: every run of every calculation, as plain JSON.

```python
from qcstore import Store

store = Store("./store")
run = store.put(output, tags=["screen"])  # identities: output.execution.identities
same = store.get(store.key(output.input_data), {"tblite": "0.8.0"})
```
"""

from importlib.metadata import version as _version

from .backend import Backend, LocalBackend
from .export import export
from .http import HttpBackend
from .index import Index
from .store import Carry, Run, Store, Withdrawal
from .verify import Report, verify

__version__ = _version("qcstore")

__all__ = [
    "__version__",
    "Backend",
    "Carry",
    "HttpBackend",
    "Index",
    "LocalBackend",
    "Report",
    "Run",
    "Store",
    "Withdrawal",
    "export",
    "verify",
]
