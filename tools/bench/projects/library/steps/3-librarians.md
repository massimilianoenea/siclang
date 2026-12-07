The librarians asked for two things. They want to see every loan not yet returned, from
everyone: `GET /loans`, oldest first, each with `"user"` (the borrower's email) besides what
`/loans/mine` shows. Members asking for it get 403 `forbidden`.

And they want to take back an item for someone who left it on their desk: a librarian may
return any loan. Members still return only their own.
