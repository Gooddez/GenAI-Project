const express = require("express");
const path = require("path");
const port = 3000

const app = express();

app.use(express.static("public"));

app.get("/", (req, res) => {
    res.send("index.html")
});

app.listen(port, () => {
    console.log(`Dashboard server is running at http://localhost:${port}`);
})