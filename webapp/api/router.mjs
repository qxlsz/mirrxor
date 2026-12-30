import { dispatch } from "../lib/router.mjs";

export default function handler(req, res) {
  return dispatch(req, res);
}
