import { test, expect } from '@playwright/test';

test.describe('Data Analysis page', () => {
  test.beforeEach(async ({ page }) => {
    // Mock auth token endpoint for all tests in this file
    await page.route('**/auth/token', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ access_token: 'e2e-test-token', token_type: 'bearer' }),
      })
    );
    // Mock user endpoint
    await page.route('**/users/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '[]' })
    );
  });

  test('renders upload area and buttons', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('Account').fill('admin');
    await page.getByLabel('Password').fill('secret');
    await page.getByRole('button', { name: 'Login' }).click();
    await expect(page).toHaveURL(/\/home$/);

    await page.getByRole('link', { name: 'Data Analysis' }).click();
    await expect(page).toHaveURL(/\/ai\/data$/);

    await expect(page.getByRole('heading', { name: 'Data Analysis' })).toBeVisible();
    await expect(page.getByText('Upload a data file')).toBeVisible();
  });

  test('shows buttons disabled without file', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('Account').fill('admin');
    await page.getByLabel('Password').fill('secret');
    await page.getByRole('button', { name: 'Login' }).click();
    await expect(page).toHaveURL(/\/home$/);
    await page.getByRole('link', { name: 'Data Analysis' }).click();
    await page.waitForURL(/\/ai\/data$/);

    await expect(page.getByRole('button', { name: 'Analyze', exact: true }).first()).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Deep Analyze', exact: true }).first()).toBeDisabled();
  });

  test('shows error message for unsupported file', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('Account').fill('admin');
    await page.getByLabel('Password').fill('secret');
    await page.getByRole('button', { name: 'Login' }).click();
    await expect(page).toHaveURL(/\/home$/);

    await page.getByRole('link', { name: 'Data Analysis' }).click();
    await page.waitForURL(/\/ai\/data$/);

    await page.route('**/ai/data', (route) =>
      route.fulfill({
        status: 400,
        contentType: 'application/json',
        body: JSON.stringify({ detail: "Unsupported file type '.txt': use one of .csv, .tsv, .xls, .xlsx, .json, .jsonl, .ndjson, .parquet, .feather, .xml, .html, .htm, .pbix" }),
      })
    );

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles({
      name: 'bad.txt',
      mimeType: 'text/plain',
      buffer: Buffer.from('test content'),
    });

    await page.getByRole('button', { name: 'Analyze', exact: true }).click();
    await expect(page.getByText('Unsupported file type')).toBeVisible();
  });
});


test.describe('Sidebar navigation', () => {
  test.beforeEach(async ({ page }) => {
    await page.route('**/auth/token', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ access_token: 'e2e-test-token', token_type: 'bearer' }),
      })
    );
    await page.route('**/users/**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '[]' })
    );
  });

  test('shows active sidebar link for Data Analysis', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('Account').fill('admin');
    await page.getByLabel('Password').fill('secret');
    await page.getByRole('button', { name: 'Login' }).click();
    await expect(page).toHaveURL(/\/home$/);

    await page.getByRole('link', { name: 'Data Analysis' }).click();
    await page.waitForURL(/\/ai\/data$/);

    const link = page.getByRole('link', { name: 'Data Analysis' });
    await expect(link).toBeVisible();
  });

  test('sidebar highlights active link', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('Account').fill('admin');
    await page.getByLabel('Password').fill('secret');
    await page.getByRole('button', { name: 'Login' }).click();
    await expect(page).toHaveURL(/\/home$/);

    await page.getByRole('link', { name: 'Data Analysis' }).click();
    await page.waitForURL(/\/ai\/data$/);

    const link = page.getByRole('link', { name: 'Data Analysis' });
    await expect(link).toHaveClass(/active/);
  });

  test('sidebar shows Data Analysis link', async ({ page }) => {
    await page.goto('/');
    await page.getByLabel('Account').fill('admin');
    await page.getByLabel('Password').fill('secret');
    await page.getByRole('button', { name: 'Login' }).click();
    await expect(page).toHaveURL(/\/home$/);

    await expect(page.getByRole('link', { name: 'Data Analysis' })).toBeVisible();
  });
});
