# Test workflows

Pagination, cleanup, concurrency and rate limits.
{ .lead }

## Pagination and cleanup

**Reading every page.** `Get All Pages` fetches page after page and returns all the items as one list. `style` says how the server signals "more":

| style | The server says | Example |
| --- | --- | --- |
| `link` (default) | a `Link: <...>; rel="next"` header | `Get All Pages    url=/repos    client=api` |
| `next_url` | a URL in the body | `... items=data    style=next_url    next_path=links.next` |
| `cursor` | a token in the body | `... items=results    style=cursor    next_path=meta.next    param=after` |
| `page` | numbered pages | `... items=data    style=page    page_size=20` |
| `offset` | an offset that grows | `... items=data    style=offset    page_size=50` |

`items` is the path to the list in each page (leave it empty when the body is the list). `max_items` stops early and `max_pages` (default 100) is a safety limit: if it is reached while the server still has more, the keyword fails instead of returning part of the data. It also fails on a cursor that repeats, and it never follows a link to a different host, so the client's credentials are not sent elsewhere (no request is made). Every page must pass `expected_status` (`2xx`). Add an operator to assert on the list: `Get All Pages    /orders    validate    len(value) == 57    items=orders    style=page`.

**Cleaning up test data.** Cleanups answer one problem: a test creates data on a real server, and something has to delete it, even when the test fails halfway.

Without cleanups, you would put the delete at the end of the test:

```robotframework
Create And Check A User
    ${resp}=    POST    url=/users    client=api    json=${user}
    ${id}=      Get Response JSON    response=${resp}    path=id
    Get Response JSON    ${resp}    name    ==    Ada     # fails here
    DELETE    url=/users/${id}    client=api                  # never reached
```

The test fails at the check, so the last line never runs. User 42 stays on the server and the next run finds old data. The usual fix is a `[Teardown]`, which Robot Framework always runs:

```robotframework
Create And Check A User
    ${resp}=    POST    url=/users    client=api    json=${user}
    ${id}=      Get Response JSON    response=${resp}    path=id
    Get Response JSON    ${resp}    name    ==    Ada
    [Teardown]    DELETE    /users/${id}    client=api
```

That is fine for one create. It breaks when the `POST` itself fails (there is no `${id}` yet), and it gets long when a test creates several things that must be removed in a certain order.

**Cleanups are a to-do list for deleting.** You write each delete on the list the moment you create something. At the end, the library sends everything on the list, newest first:

```robotframework
Create A User And An Order
    ${u}=      POST    url=/users     client=api    json=${user}
    ${uid}=    Get Response JSON    response=${u}    path=id
    Add Cleanup    method=DELETE    url=/users/${uid}    client=api      # "delete this user later"

    ${o}=      POST    url=/orders    client=api    json={"user": ${uid}}
    ${oid}=    Get Response JSON    response=${o}    path=id
    Add Cleanup    method=DELETE    url=/orders/${oid}   client=api      # "delete this order later"

    Get Response JSON    ${o}    status    ==    paid          # may fail

    [Teardown]    Run Cleanups
```

`Add Cleanup` sends nothing. It only writes "delete this" on the list. `Run Cleanups` goes through the list and sends the deletes, newest first: here the order, then the user, because the order belongs to the user and must go first. If the test fails at the `status` check, the list already holds both deletes, so both still run.

| Keyword | In one line |
| --- | --- |
| `Add Cleanup` | Write a delete on the list. Does not send anything. |
| `Run Cleanups` | Send everything on the list now. Put it in `[Teardown]`. |
| `Clear Cleanups` | Tear up the list without sending it. Rarely needed. |

**A few things to know**

- **Already gone is fine.** If the server answers `404` or `410`, the thing was already deleted, which counts as success. Pass `expected_status` to `Add Cleanup` to change that.
- **One failure does not stop the rest.** Every delete on the list is tried. The failures are then listed together, and a test that had passed is failed so leftover data is not missed.
- **Forgot the teardown?** The library sends that test's list when the test ends anyway, but write `[Teardown]    Run Cleanups` so it is visible.
- **Created in a suite setup?** Add the cleanup there. It is sent at the end of the suite, or earlier with `Run Cleanups    scope=all`.
- **Closing or replacing a client** (`Close HTTP Client`, `Close All HTTP Clients`, or `Create HTTP Client` with an existing name) first sends the deletes that belong to that client, while it is still open.
- **Each delete is sent once.** Running `Run Cleanups` a second time sends nothing more.

**When you want to keep the data.** After a failed test you may want to look at what it created. `Clear Cleanups` tears up the list so nothing is deleted:

```robotframework
Look At A Failing Order
    Add Cleanup    method=DELETE    url=/orders/${order_id}    client=api
    Clear Cleanups        # changed my mind: keep this order on the server to inspect it
```

**Do you need them?** Only if your tests create data on a server. A test that only reads, or one that runs against an environment reset before every run, does not. If one `[Teardown]` with a single delete is enough, use that.

## Concurrency and rate limits

Some bugs only appear when two requests arrive together: a coupon used twice, a payment taken twice, a counter that loses an update. `Send Concurrently` sends the same request many times at the same moment, each in its own thread, and returns every response in order:

```robotframework
${resps}=    Send Concurrently    method=POST    url=/orders/42/pay    count=5    client=api    json=${payment}
Summarize Responses    ${resps}    by_class."2xx"    ==    1       # exactly one payment goes through
Summarize Responses    ${resps}    statuses."409"    ==    4
```

| Need | How |
| --- | --- |
| The same request N times together | `Send Concurrently    method=POST    url=/x    count=10` (up to 1000; all in flight at once, up to 100) |
| Different requests together | `Send Requests Concurrently    requests=${{ [$pay, $cancel] }}`, each item a dictionary with `method`, `url` and the usual options |
| A steady stream rather than one burst | `workers=5` runs five at a time as slots free up |
| Pace a client below a limit | `Set Request Rate    client=api    per_second=5` (at most 5 calls start per second, evenly spaced); `0` turns it off |
| What the server says about its limit | `Get Rate Limit    ${resp}    remaining    >    0`. Fields: `limit`, `remaining`, `used`, `reset_seconds`, `retry_after`. Reads `X-RateLimit-*`, `RateLimit-*`, `RateLimit:` and `Retry-After` |
| Statuses and timing over many calls | `Summarize Responses    responses=${resps}` gives `count`, `statuses`, `by_class`, `min_ms`, `mean_ms`, `p50_ms`, `p95_ms`, `max_ms`; add a JMESPath such as `statuses."429"` and an operator to assert |

A request that cannot complete (refused connection, timeout, or a status `expected_status` rejects) does not stop the others. When all have finished the keyword fails once and lists each failure with its index. Use the default `expected_status="ANY"` to look at the statuses yourself.

OAuth2 clients renew their token once however many threads need one, and HAR files stay complete. Several requests together are a test of correctness, not a load test: a few dozen is typical. For sustained load use a tool built for it.
