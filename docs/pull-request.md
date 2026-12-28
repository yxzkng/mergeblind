# A clean merge that breaks a receipt

[Pull request #1](https://github.com/yxzkng/mergeblind/pull/1) added a receipt preview while the target branch changed the checkout API. Git could combine the files. The preview would import a missing function, omit the new currency argument and read a retired setting.

The [first Actions run](https://github.com/yxzkng/mergeblind/actions/runs/52342853236) caught all three problems. The report below is regenerated from the original two commits so the evidence remains available when the [bot comment](https://github.com/yxzkng/mergeblind/pull/1#issuecomment-8157798975) updates.

<!-- mergeblind:review:v1 -->

### MergeBlind · 3 integration risks

base [`d7e63935`](https://github.com/yxzkng/mergeblind/commit/d7e639355f27f623165b17a3ab08012339d3d130) · head [`6b4aec81`](https://github.com/yxzkng/mergeblind/commit/6b4aec8106159808edfd005a9071fdd79f45a6e7)

Merged tree · 25 files · 62 functions · 192 calls · 1 env key · 1 env read

#### `removed-function` · `examples.checkout.billing.receipt`

head adds a call to a function removed on base.

- head · [`examples/checkout/email_receipt.py:9`](https://github.com/yxzkng/mergeblind/blob/6b4aec8106159808edfd005a9071fdd79f45a6e7/examples/checkout/email_receipt.py#L9) · `New call`
- head · [`examples/checkout/billing.py:4`](https://github.com/yxzkng/mergeblind/blob/6b4aec8106159808edfd005a9071fdd79f45a6e7/examples/checkout/billing.py#L4) · `Previous function (order_id)`

Migrate the caller or retain a compatibility wrapper.

#### `incompatible-call` · `examples.checkout.billing.total`

The call added on head cannot bind to the parameters on base.

- head · [`examples/checkout/email_receipt.py:10`](https://github.com/yxzkng/mergeblind/blob/6b4aec8106159808edfd005a9071fdd79f45a6e7/examples/checkout/email_receipt.py#L10) · `New call`
- head · [`examples/checkout/billing.py:8`](https://github.com/yxzkng/mergeblind/blob/6b4aec8106159808edfd005a9071fdd79f45a6e7/examples/checkout/billing.py#L8) · `Previous function (cents)`
- base · [`examples/checkout/billing.py:4`](https://github.com/yxzkng/mergeblind/blob/d7e639355f27f623165b17a3ab08012339d3d130/examples/checkout/billing.py#L4) · `New function (cents, *, currency)`

Update the arguments or keep a compatible function signature.

#### `removed-env-key` · `MAIL_HOST`

head reads a key removed from the environment template on base.

- head · [`examples/checkout/email_receipt.py:8`](https://github.com/yxzkng/mergeblind/blob/6b4aec8106159808edfd005a9071fdd79f45a6e7/examples/checkout/email_receipt.py#L8) · `New environment read`
- head · [`examples/checkout/.env.example:1`](https://github.com/yxzkng/mergeblind/blob/6b4aec8106159808edfd005a9071fdd79f45a6e7/examples/checkout/.env.example#L1) · `Previous template key`

Check the deployment configuration and update the reader or template.

Reproduce from a full clone with both commits available

```sh
mergeblind scan d7e639355f27f623165b17a3ab08012339d3d130 6b4aec8106159808edfd005a9071fdd79f45a6e7
```

## Verify the fix

The [revised preview](../examples/checkout/email_receipt.py) builds the subject locally, passes the currency explicitly and reads the new key. Compare both versions from a full clone. The second comparison uses the fix before the target was merged into the PR.

```sh
python3 -m mergeblind scan d7e6393 6b4aec8 --scope examples/checkout
python3 -m mergeblind scan d7e6393 f0bd638000 --scope examples/checkout --fail
```

To try the fixed example from the repository root, run the following command. It returns a tuple and never contacts a mail server.

```sh
SMTP_HOST=localhost python3 -c 'from examples.checkout.email_receipt import preview; print(preview(42, 1250))'
```

[Install the workflow](../.github/workflows/mergeblind.yml) · [Configuration](../README.md#review-pull-requests)
